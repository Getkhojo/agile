"""Emails to job applicants and HR.

Uses the same SMTP settings as the rest of the site (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_FROM).
Optional:
  CAREERS_MAIL_FROM   sender shown to candidates, e.g. "Agile Tech Experts Careers <info@agiletechexpert.com>"
                      (defaults to SMTP_FROM)
  HR_REPLY_TO         where candidate replies go (defaults to the sender)
  HIRING_FOLLOWUP_DAYS  days without any HR action before the automatic update mail (default 7, 0 = off)

Every mail goes as plain text + a simple branded HTML version.
"""
import html
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr

SITE = "https://agiletechexpert.com"
COMPANY = "Agile Tech Experts Pvt. Ltd."
FOLLOWUP_DAYS = int(os.environ.get("HIRING_FOLLOWUP_DAYS", "7") or 0)
last_error = ""


def smtp_ready():
    return bool(os.environ.get("SMTP_HOST"))


def _sender(for_candidate):
    raw = (os.environ.get("CAREERS_MAIL_FROM") if for_candidate else "") or os.environ.get("SMTP_FROM") \
        or os.environ.get("SMTP_USER", "")
    name, addr = parseaddr(raw)
    if not addr:
        return raw
    return formataddr((name or ("Agile Tech Experts Careers" if for_candidate else "Agile Tech Experts"), addr))


def send(to, subject, text, html_body=None, candidate=False):
    """True when the SMTP server accepted the mail."""
    host = os.environ.get("SMTP_HOST", "")
    if not host or not to:
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = _sender(candidate)
    msg["To"] = to
    reply = os.environ.get("HR_REPLY_TO", "") if candidate else ""
    if reply:
        msg["Reply-To"] = reply
    msg["Message-ID"] = make_msgid(domain="agiletechexpert.com")
    if candidate:
        msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "")
    try:
        if port == 465:
            s = smtplib.SMTP_SSL(host, port, timeout=15, context=ssl.create_default_context())
        else:
            s = smtplib.SMTP(host, port, timeout=15)
            s.ehlo()
            if s.has_extn("starttls"):
                s.starttls(context=ssl.create_default_context())
                s.ehlo()
        with s:
            if user:
                s.login(user, os.environ.get("SMTP_PASS", ""))
            s.send_message(msg)
        return True
    except Exception as ex:  # never break the request because of mail
        global last_error
        last_error = "%s: %s" % (ex.__class__.__name__, str(ex)[:300])
        print("mail to %s failed: %s" % (to, last_error), flush=True)
        return False


def _html(title, paras, ref=None):
    esc = html.escape
    body = "".join('<p style="margin:0 0 14px">%s</p>' % p for p in paras)
    ref_html = ('<p style="margin:0 0 14px;padding:10px 14px;background:#effcfa;border-radius:8px;font-size:14px">'
                'Reference number: <b>%s</b></p>' % esc(ref)) if ref else ""
    return ("""<!doctype html><html><body style="margin:0;background:#f4f6fb;font-family:Segoe UI,Arial,sans-serif;color:#1d2433">
<table role="presentation" width="100%%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;background:#fff;border-radius:14px;overflow:hidden">
<tr><td style="background-color:#0f2a35;background:linear-gradient(135deg,#0f2a35,#0e7f74);padding:22px 28px;color:#fff">
<div style="font-size:20px;font-weight:700">Agile Tech Experts</div><div style="font-size:13px;opacity:.85">Careers</div></td></tr>
<tr><td style="padding:26px 28px;font-size:15px;line-height:1.6"><h2 style="margin:0 0 16px;font-size:19px;color:#0f2a35">%s</h2>%s%s</td></tr>
<tr><td style="padding:16px 28px;background:#f8f9fc;font-size:12px;color:#6b7280">%s · <a href="%s" style="color:#0e7f74">agiletechexpert.com</a><br>
This is an automatic message from our hiring system.</td></tr></table></td></tr></table></body></html>"""
            % (esc(title), body, ref_html, esc(COMPANY), SITE))


def _sign_off():
    return "Warm regards,\nHR Team\n%s\n%s\n" % (COMPANY, SITE)


def thank_you(app, job_title):
    """Sent right after a candidate submits."""
    name = (app["name"] or "").split()[0] if app["name"] else "Candidate"
    subj = "Thank you for applying: %s" % job_title
    lines = [
        "Dear %s," % name,
        "Thank you for applying for the position of %s at Agile Tech Experts. We have received your application, "
        "your video introduction and your CV." % job_title,
        "Our HR team reviews every application carefully. We will connect with you as soon as possible if your "
        "profile is shortlisted.",
        "Please keep your reference number for any future communication.",
    ]
    text = "\n\n".join(lines[:3]) + "\n\nReference number: %s\n\n%s\n\n%s" % (app["ref"], lines[3], _sign_off())
    paras = [html.escape(l) for l in lines]
    paras[2] = "<b>%s</b>" % paras[2]
    paras.append("Warm regards,<br>HR Team<br>%s" % html.escape(COMPANY))
    return send(app["email"], subj, text, _html("We received your application", paras, app["ref"]), candidate=True)


def followup(app, job_title):
    """Sent once when nobody from HR has acted on the application for FOLLOWUP_DAYS days."""
    name = (app["name"] or "").split()[0] if app["name"] else "Candidate"
    subj = "Update on your application: %s" % job_title
    lines = [
        "Dear %s," % name,
        "Thank you once again for your interest in the %s position at Agile Tech Experts and for your patience." % job_title,
        "We received a large number of applications for this role. At this time we are moving ahead with profiles "
        "that most closely match our current requirements, so we will not be able to take your application further "
        "for this opening.",
        "This is not a reflection of your abilities. We have kept your profile in our talent pool, and our HR team "
        "will reach out to you if a suitable opening comes up.",
        "We wish you every success in your career.",
    ]
    text = "\n\n".join(lines) + "\n\nReference number: %s\n\n%s" % (app["ref"], _sign_off())
    paras = [html.escape(l) for l in lines] + ["Warm regards,<br>HR Team<br>%s" % html.escape(COMPANY)]
    return send(app["email"], subj, text, _html("An update on your application", paras, app["ref"]), candidate=True)


def regret(app, job_title):
    """Sent when HR marks the application as Rejected (if they keep the tick on)."""
    name = (app["name"] or "").split()[0] if app["name"] else "Candidate"
    subj = "Your application for %s" % job_title
    lines = [
        "Dear %s," % name,
        "Thank you for taking the time to apply for the %s position at Agile Tech Experts." % job_title,
        "After careful review, we have decided to move forward with other candidates whose experience more closely "
        "matches this role.",
        "We have kept your profile on file and may contact you about future openings that fit your background.",
        "We wish you all the best in your job search.",
    ]
    text = "\n\n".join(lines) + "\n\nReference number: %s\n\n%s" % (app["ref"], _sign_off())
    paras = [html.escape(l) for l in lines] + ["Warm regards,<br>HR Team<br>%s" % html.escape(COMPANY)]
    return send(app["email"], subj, text, _html("Thank you for applying", paras, app["ref"]), candidate=True)


def hr_alert(to, app, job_title):
    text = ("New application %s for %s\n\nName: %s\nPhone: %s\nEmail: %s\nCity: %s\nExperience: %s years\n"
            "Expected: %s LPA\nEnglish test: %s/%s\n\nOpen the staff portal > Hiring to see the answers, video and CV:\n"
            "%s/portal/admin/#hiring/%s\n" % (app["ref"], job_title, app["name"], app["phone"], app["email"], app["city"],
                                      app["total_exp"], app["expected_ctc"], app["grammar_score"], app["grammar_total"],
                                      SITE, app["id"]))
    return send(to, "New application %s: %s for %s" % (app["ref"], app["name"], job_title), text)
