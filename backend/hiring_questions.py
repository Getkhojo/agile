"""Question bank for the careers application form (Agile Tech Experts).

One question set per job code. A job post points at a set with `question_set` (default: its own code),
so a new post for an existing profile reuses that profile's questions.

Question types
  yesno     Yes / No, with an optional detail box when the answer is Yes (`detail` = the box label)
  select    one choice from `options`
  multi     any number of `options`
  number    a number (min / max)
  text      one line
  long      a paragraph (max 1500 characters)
  url       a web address

The English test answer key (`answer`) never leaves the server: the form gets the questions only,
the score is worked out when the application is saved.
"""

COMMON = [
    {"id": "worked_agile", "type": "yesno", "q": "Have you ever worked with Agile Tech Experts before?",
     "detail": "When, and in which role?"},
    {"id": "worked_dialer", "type": "yesno", "q": "Have you worked with a dialer, call-centre or telecom software company?",
     "detail": "Company name and what you did there"},
    {"id": "worked_abroad", "type": "yesno", "q": "Have you worked outside India, or with clients outside India?",
     "detail": "Which country or clients?"},
    {"id": "languages", "type": "multi", "q": "Languages you speak comfortably at work",
     "options": ["Hindi", "English", "Punjabi", "Gujarati", "Marathi", "Bengali", "Tamil", "Telugu", "Other"]},
    {"id": "work_mode", "type": "select", "q": "Which way of working suits you?",
     "options": ["From the office (Greater Noida West)", "Remote", "Either"]},
    {"id": "join_in", "type": "select", "q": "How soon can you join?",
     "options": ["Immediately", "Within 15 days", "Within 30 days", "Within 60 days", "More than 60 days"]},
]

GRAMMAR = [
    {"id": "g1", "q": "She ___ to the office every day.", "options": ["go", "goes", "going", "gone"], "answer": 1},
    {"id": "g2", "q": "Choose the correct sentence.",
     "options": ["He don't know the answer.", "He doesn't knows the answer.", "He doesn't know the answer.", "He not know the answer."],
     "answer": 2},
    {"id": "g3", "q": "If I ___ you, I would accept the offer.", "options": ["was", "were", "am", "be"], "answer": 1},
    {"id": "g4", "q": "We have been working here ___ 2022.", "options": ["for", "from", "since", "at"], "answer": 2},
    {"id": "g5", "q": "Choose the correct spelling.", "options": ["Recieve", "Receive", "Receeve", "Riceive"], "answer": 1},
    {"id": "g6", "q": "Each of the employees ___ a laptop.", "options": ["have", "are having", "has", "having"], "answer": 2},
    {"id": "g7", "q": "Please find the report ___ with this email.", "options": ["attach", "attached", "attaching", "attaches"], "answer": 1},
    {"id": "g8", "q": "I look forward to ___ from you.", "options": ["hear", "hearing", "heard", "have heard"], "answer": 1},
    {"id": "g9", "q": "Which word means the same as \"prompt\" (in \"a prompt reply\")?",
     "options": ["Late", "Quick", "Rude", "Long"], "answer": 1},
    {"id": "g10", "q": "Choose the passive form of: \"The client signed the contract.\"",
     "options": ["The contract signed the client.", "The contract was signed by the client.",
                 "The contract is signing by the client.", "The client was signed by the contract."], "answer": 1},
    {"id": "g11", "q": "Neither the manager nor the team members ___ aware of the change.",
     "options": ["was", "is", "were", "be"], "answer": 2},
    {"id": "g12", "q": "Choose the correct sentence.",
     "options": ["Their going to call you tomorrow.", "They're going to call you tomorrow.",
                 "There going to call you tomorrow.", "Theyre going to call you tomorrow."], "answer": 1},
]

RAPID_COMMON = [
    {"id": "r_why", "q": "In one line: why should we hire you?"},
    {"id": "r_agile", "q": "In one line: what do you think Agile Tech Experts does?"},
]

SETS = {
    "AG100": {
        "label": "HR Executive",
        "questions": [
            {"id": "hires_month", "type": "number", "q": "How many hires have you closed in a month, at your best?", "min": 0, "max": 500},
            {"id": "portals", "type": "multi", "q": "Which hiring portals have you used?",
             "options": ["Naukri", "LinkedIn", "Indeed", "Apna", "WorkIndia", "Shine", "Internshala", "Other"]},
            {"id": "volume_hiring", "type": "yesno", "q": "Have you done bulk hiring for telecalling or BPO roles?",
             "detail": "How many positions, and in how much time?"},
            {"id": "payroll", "type": "yesno", "q": "Have you prepared attendance and payroll inputs?"},
            {"id": "statutory", "type": "select", "q": "Your knowledge of PF, ESIC and other statutory compliance",
             "options": ["None", "Basic", "Hands-on (filed or managed it)"]},
            {"id": "posh", "type": "yesno", "q": "Have you run POSH awareness or handled employee grievances?"},
            {"id": "hrms_tools", "type": "text", "q": "Which HRMS or payroll software have you used?"},
        ],
        "rapid": [
            {"id": "r1", "q": "A new joiner does not turn up on day one. What is the first thing you do?"},
            {"id": "r2", "q": "Name three things that must be in an offer letter."},
            {"id": "r3", "q": "What does CTC mean, in one line?"},
        ],
        "assignment": "Write a LinkedIn job post for \"Telecaller (Hindi and English), 10 openings, Greater Noida West\". "
                      "Then list the 5 screening questions you would ask on the first phone call.",
    },
    "AG101": {
        "label": "Digital Marketing & Freelance Business Development Executive",
        "questions": [
            {"id": "channels", "type": "multi", "q": "Which channels have you run yourself?",
             "options": ["SEO", "Google Ads", "Meta (Facebook/Instagram) Ads", "LinkedIn", "Email marketing",
                         "Content / blogs", "YouTube", "WhatsApp marketing"]},
            {"id": "ad_budget", "type": "select", "q": "Largest monthly ad budget you have managed",
             "options": ["None yet", "Up to ₹25,000", "₹25,000 – ₹1 lakh", "₹1 – 5 lakh", "Above ₹5 lakh"]},
            {"id": "freelance", "type": "multi", "q": "Freelance platforms you have bid or won work on",
             "options": ["Upwork", "Fiverr", "Freelancer", "PeoplePerHour", "LinkedIn", "None yet"]},
            {"id": "proposals", "type": "text", "q": "In the last 6 months: proposals sent / projects won (e.g. 40 / 3)"},
            {"id": "tools", "type": "multi", "q": "Tools you use",
             "options": ["Canva", "Google Analytics", "Search Console", "Meta Business Suite", "SEMrush / Ahrefs", "ChatGPT / AI tools"]},
            {"id": "portfolio", "type": "url", "q": "Link to your work (portfolio, campaign, profile or page you grew)"},
        ],
        "rapid": [
            {"id": "r1", "q": "What is the difference between CTR and conversion rate?"},
            {"id": "r2", "q": "Name one way to get a first client on Upwork."},
            {"id": "r3", "q": "Which channel would you start with to sell an IVR service, and why?"},
        ],
        "assignment": "1) Write a LinkedIn post about Agile's IVR service for small businesses. "
                      "2) Write 3 short Google Ads headlines for it. "
                      "3) Write the first 3 lines of an Upwork proposal for a client who wants an AI voice bot for their call centre.",
    },
    "AG102": {
        "label": "IT Sales Executive",
        "questions": [
            {"id": "products", "type": "multi", "q": "What have you sold?",
             "options": ["Software / SaaS", "IVR / dialer / call centre", "Telecom (SIP, numbers, bulk SMS)",
                         "Hardware / networking", "Cloud / hosting", "Other IT services"]},
            {"id": "market", "type": "select", "q": "Mostly selling to",
             "options": ["Businesses (B2B)", "Consumers (B2C)", "Both"]},
            {"id": "deal_size", "type": "select", "q": "Your usual deal size",
             "options": ["Under ₹50,000", "₹50,000 – ₹5 lakh", "₹5 – 25 lakh", "Above ₹25 lakh"]},
            {"id": "target", "type": "text", "q": "Last role: monthly or quarterly target and how much you achieved (e.g. ₹10 lakh / 112%)"},
            {"id": "enterprise", "type": "yesno", "q": "Have you closed deals with large companies or government?",
             "detail": "Which ones (no confidential details)?"},
            {"id": "crm", "type": "text", "q": "Which CRM have you used?"},
        ],
        "rapid": [
            {"id": "r1", "q": "A client says \"your price is too high\". What do you say first?"},
            {"id": "r2", "q": "In one line, what does an IVR do?"},
            {"id": "r3", "q": "What is the difference between a lead and a prospect?"},
        ],
        "assignment": "A hospital wants to replace its old analog EPBX with an IP-PBX that records calls and calls patients "
                      "for feedback. Write a short email pitch to their administrator, and list 5 questions you would ask "
                      "in the first meeting.",
    },
    "AG103": {
        "label": "Business Executive",
        "questions": [
            {"id": "sales_type", "type": "select", "q": "Your sales experience is mostly",
             "options": ["Field sales", "Inside sales (phone / online)", "Both", "No sales experience yet"]},
            {"id": "vehicle", "type": "yesno", "q": "Do you have your own two-wheeler and a driving licence?"},
            {"id": "lead_methods", "type": "multi", "q": "How have you found new customers?",
             "options": ["Cold calling", "Door-to-door visits", "Referrals", "WhatsApp", "LinkedIn", "Events / exhibitions", "Other"]},
            {"id": "achievement", "type": "text", "q": "Your target achievement in the last 3 months (e.g. 95%, 110%, 102%)"},
            {"id": "industries", "type": "text", "q": "Which industries or kinds of shops have you sold to?"},
        ],
        "rapid": [
            {"id": "r1", "q": "How many sales visits or calls can you do in a day?"},
            {"id": "r2", "q": "A shop owner says \"not interested\". What do you say next?"},
            {"id": "r3", "q": "Name two businesses near you that would need bulk SMS."},
        ],
        "assignment": "Write a WhatsApp message to a local business owner introducing Agile's bulk SMS and missed-call "
                      "service. Then write how you would plan your first week of visits in your area.",
    },
}

# Job posts created on first start (the owner edits or closes them in the portal: Job posts).
SEED_JOBS = [
    {"code": "AG100", "title": "HR Executive", "department": "Human Resources", "experience": "1–4 years",
     "summary": "Run hiring end to end for a growing telecom and AI-calling company, and look after our people from joining to exit.",
     "responsibilities": "Source, screen and close candidates for sales, support and technical roles\n"
                         "Bulk hiring for telecalling and business roles when needed\n"
                         "Onboarding, attendance, leave records and payroll inputs\n"
                         "Keep HR policies, POSH and statutory records up to date\n"
                         "Be the first point of contact for employee questions",
     "requirements": "Graduate; MBA/PGDM in HR preferred\n"
                     "Hands-on with job portals and LinkedIn\n"
                     "Clear spoken and written English and Hindi\n"
                     "Organised, discreet and quick to follow up"},
    {"code": "AG101", "title": "Digital Marketing & Freelance Business Development Executive", "department": "Marketing",
     "experience": "1–3 years",
     "summary": "Grow Agile's leads online and win projects on freelance platforms for our AI calling, IVR and messaging services.",
     "responsibilities": "Plan and run SEO, Google Ads, Meta and LinkedIn campaigns\n"
                         "Write posts, ad copy and landing-page text\n"
                         "Bid on Upwork, Fiverr and similar platforms and follow up with clients\n"
                         "Track leads, cost per lead and conversions every week",
     "requirements": "Proven work on at least two paid or organic channels\n"
                     "Freelance bidding experience is a strong plus\n"
                     "Good written English\n"
                     "Comfortable with Canva, Analytics and AI writing tools"},
    {"code": "AG102", "title": "IT Sales Executive", "department": "Sales", "experience": "1–5 years",
     "summary": "Sell IVR, dialer, WebRTC calling, bulk SMS and AI calling solutions to businesses across India.",
     "responsibilities": "Generate and qualify leads, run demos and close deals\n"
                         "Understand a client's calling setup and propose the right solution\n"
                         "Prepare quotations with the technical team\n"
                         "Keep the CRM updated and meet monthly targets",
     "requirements": "B2B software, telecom or IT sales experience\n"
                     "Confident on calls and in meetings\n"
                     "Good English and Hindi\n"
                     "Telecom / call-centre product knowledge is a plus"},
    {"code": "AG103", "title": "Business Executive", "department": "Sales", "experience": "0–3 years",
     "summary": "Meet and call local businesses, introduce Agile's services and bring in new customers.",
     "responsibilities": "Visit and call shops, clinics, schools and offices in your area\n"
                         "Explain bulk SMS, missed-call, IVR and WhatsApp services simply\n"
                         "Collect requirements and pass qualified leads to the sales team\n"
                         "Report visits and results every day",
     "requirements": "12th pass or graduate\n"
                     "Good communication in Hindi; basic English\n"
                     "Own two-wheeler preferred for field work\n"
                     "Freshers with a sales attitude are welcome"},
]


# A post with no profile-specific set still gets the common questions, the English test and these.
GENERIC = {
    "label": "General",
    "questions": [],
    "rapid": [{"id": "r1", "q": "What are you best at, in one line?"}],
    "assignment": "Describe one piece of work you are proud of: what the problem was, what you did, and the result.",
}


def form_for(code):
    """The form a candidate fills for a question set, without answer keys."""
    s = SETS.get(code) or GENERIC
    return {
        "common": COMMON,
        "questions": s["questions"],
        "grammar": [{"id": g["id"], "q": g["q"], "options": g["options"]} for g in GRAMMAR],
        "rapid": RAPID_COMMON + s["rapid"],
        "assignment": s["assignment"],
    }


def grade_grammar(answers):
    """answers: {question id: chosen option index}. Returns (score, total, detail list)."""
    detail, score = [], 0
    for g in GRAMMAR:
        chosen = answers.get(g["id"])
        ok = isinstance(chosen, int) and chosen == g["answer"]
        score += 1 if ok else 0
        detail.append({"id": g["id"], "q": g["q"], "chosen": g["options"][chosen] if isinstance(chosen, int) and 0 <= chosen < len(g["options"]) else None,
                       "correct": g["options"][g["answer"]], "ok": ok})
    return score, len(GRAMMAR), detail
