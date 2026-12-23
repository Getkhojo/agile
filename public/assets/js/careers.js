/* Agile Tech Expert - careers list and job application form (vanilla JS, talks to /api/careers/*) */
(function () {
  "use strict";
  var API = (window.ATE && window.ATE.apiBase) || "/api";
  var ROOT = window.ATE_ROOT || "/";
  var VIDEO_SECONDS = 60, VIDEO_MAX = 95 * 1024 * 1024, CV_MAX = 5 * 1024 * 1024;

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function $(sel, el) { return (el || document).querySelector(sel); }
  function $$(sel, el) { return Array.prototype.slice.call((el || document).querySelectorAll(sel)); }
  function getJSON(path) {
    return fetch(API + path, { credentials: "same-origin" }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.detail || "Server error " + r.status); return d; });
    });
  }
  function day(s) { var d = new Date(s); return isNaN(d) ? "" : d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }); }
  function mb(n) { return n < 1048576 ? Math.max(1, Math.round(n / 1024)) + " KB" : (n / 1048576).toFixed(n < 10485760 ? 1 : 0) + " MB"; }
  var ICON = {
    pin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>',
    bag: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="7" width="18" height="13" rx="2.5"/><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7M3 12.5h18"/></svg>',
    clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
    cam: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="6" width="13" height="12" rx="2.5"/><path d="M16 10.5l5-3v9l-5-3"/></svg>',
    up: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4M6 10l6-6 6 6M4 20h16"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'
  };

  // ================================================================ careers list
  var list = $("#carJobs");
  if (list) {
    getJSON("/careers/jobs").then(function (d) {
      if (!d.jobs.length) {
        list.innerHTML = '<div class="car-empty"><b>No openings right now.</b><span>New roles are posted here first. You can also email your CV to info@agiletechexpert.com.</span></div>';
        return;
      }
      list.innerHTML = d.jobs.map(function (j) {
        return '<article class="car-job glass">' +
          '<div class="car-job-top"><span class="chip">' + esc(j.code) + "</span><span class=\"car-dept\">" + esc(j.department || "") + "</span></div>" +
          "<h3>" + esc(j.title) + "</h3><p>" + esc(j.summary) + "</p>" +
          '<ul class="car-meta"><li>' + ICON.pin + esc(j.location) + "</li><li>" + ICON.bag + esc(j.job_type) + " · " + esc(j.work_mode) +
          "</li><li>" + ICON.clock + esc(j.experience || "Any experience") + "</li></ul>" +
          '<a class="btn btn-p btn-sm" href="' + ROOT + "careers/apply/?job=" + encodeURIComponent(j.code) + '">View &amp; apply ' + ICON.arrow + "</a></article>";
      }).join("");
    }).catch(function (e) { list.innerHTML = '<p class="muted">Could not load openings (' + esc(e.message) + "). Please refresh.</p>"; });
  }

  // ================================================================ application form
  var box = $("#carApply");
  if (!box) return;
  var body = $("#carBody"), lead = $("#carLead");
  var code = (new URLSearchParams(location.search).get("job") || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  var JOB = null, FORM = null, QUALS = [];
  var DRAFT_KEY = "ate-apply-" + code;
  var state = { step: 0, answers: {}, grammar: {}, rapid: {}, grammarSeconds: null, testToken: "", testResult: "", maxStep: 0, video: null, cv: null };
  var STEPS = ["About you", "Education & experience", "Screening", "English test", "Rapid round", "Video & CV"];

  if (!code) { showClosed("Choose a position on the careers page."); return; }
  getJSON("/careers/jobs/" + encodeURIComponent(code)).then(function (d) {
    if (!d.open) { showClosed("“" + d.job.title + "” (" + d.job.code + ") is no longer open."); return; }
    JOB = d.job; FORM = d.form; QUALS = d.qualifications;
    document.title = JOB.title + " (" + JOB.code + ") | Careers | Agile Tech Expert";
    $("#h1").textContent = JOB.title;
    lead.innerHTML = '<span class="chip">' + esc(JOB.code) + "</span> " + esc(JOB.department || "") + " · " + esc(JOB.location) + " · " + esc(JOB.experience || "");
    jobSchema();
    restore();
    loadRobot();
    render();
  }).catch(function (e) { showClosed(e.message); });

  function showClosed(text) {
    lead.textContent = text;
    body.innerHTML = '<div class="car-empty"><b>This position is closed.</b><span>See the roles that are open now.</span>' +
      '<a class="btn btn-p btn-sm" href="' + esc(box.getAttribute("data-careers")) + '">Open positions ' + ICON.arrow + "</a></div>";
  }

  function jobSchema() {
    var s = {
      "@context": "https://schema.org", "@type": "JobPosting", title: JOB.title, identifier: { "@type": "PropertyValue", name: "Agile Tech Experts", value: JOB.code },
      description: "<p>" + esc(JOB.summary) + "</p><ul>" + JOB.responsibilities.concat(JOB.requirements).map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul>",
      datePosted: (JOB.posted_at || "").slice(0, 10), employmentType: /part/i.test(JOB.job_type) ? "PART_TIME" : "FULL_TIME",
      hiringOrganization: { "@type": "Organization", name: "Agile Tech Experts Pvt. Ltd.", sameAs: "https://agiletechexpert.com", logo: "https://agiletechexpert.com/assets/img/icon-512.png" },
      jobLocation: { "@type": "Place", address: { "@type": "PostalAddress", addressLocality: "Greater Noida West", addressRegion: "Uttar Pradesh", postalCode: "201306", addressCountry: "IN" } }
    };
    if (JOB.closes_on) s.validThrough = JOB.closes_on + "T23:59:59+05:30";
    if (/remote/i.test(JOB.work_mode)) s.jobLocationType = "TELECOMMUTE";
    var tag = document.createElement("script"); tag.type = "application/ld+json"; tag.textContent = JSON.stringify(s); document.head.appendChild(tag);
  }

  // ---------- draft (everything except files) survives a refresh
  function save() {
    try {
      var f = {}; $$("[data-k]", body).forEach(function (el) { f[el.getAttribute("data-k")] = el.type === "checkbox" ? el.checked : el.value; });
      state.fields = Object.assign(state.fields || {}, f);
      localStorage.setItem(DRAFT_KEY, JSON.stringify({ step: state.step, fields: state.fields, answers: state.answers, grammar: state.grammar, rapid: state.rapid,
        grammarSeconds: state.grammarSeconds, testToken: state.testToken, testResult: state.testResult,
        maxStep: state.maxStep, at: Date.now() }));
    } catch (e) { /* storage blocked: the form still works */ }
  }
  function restore() {
    try {
      var d = JSON.parse(localStorage.getItem(DRAFT_KEY) || "null");
      if (!d || Date.now() - d.at > 3 * 86400000) return;
      ["fields", "answers", "grammar", "rapid", "grammarSeconds", "testToken", "testResult", "maxStep"].forEach(function (k) { if (d[k] != null) state[k] = d[k]; });
      state.step = Math.min(d.step || 0, 4);
    } catch (e) { /* ignore */ }
  }
  function val(k) { return (state.fields || {})[k] == null ? "" : state.fields[k]; }

  // ---------- shell
  function render() {
    var s = state.step;
    state.maxStep = Math.max(state.maxStep || 0, s);
    var bar = '<ol class="car-progress" aria-label="Steps">' + STEPS.map(function (t, i) {
      var reach = i <= state.maxStep && i !== s;
      var inner = "<b>" + (i < s || (reach && i < state.maxStep) ? ICON.check : i + 1) + "</b><span>" + esc(t) + "</span>";
      return '<li class="' + (i < s ? "done" : i === s ? "on" : reach ? "done" : "") + (reach ? " car-go" : "") + '"' + (i === s ? ' aria-current="step"' : "") +
        (reach ? ' data-goto="' + i + '" role="button" tabindex="0" title="Go to: ' + esc(t) + '"' : "") + ">" + inner + "</li>";
    }).join("") + "</ol>";
    var html = bar + (s === 0 ? jobInfo() : "") + '<form class="car-form" novalidate><div class="car-step">' + [stepAbout, stepEdu, stepScreen, stepTest, stepRapid, stepFiles][s]() + "</div>" +
      '<p class="status err car-err" role="alert" hidden></p><div class="car-nav">' +
      (s > 0 ? '<button type="button" class="btn btn-g" data-back>Back</button>' : "<span></span>") +
      (s < STEPS.length - 1 ? '<button type="submit" class="btn btn-p">Continue ' + ICON.arrow + "</button>"
        : '<button type="submit" class="btn btn-p" data-submit>Submit application ' + ICON.arrow + "</button>") + "</div></form>";
    body.innerHTML = html;
    var form = $("form", body);
    form.addEventListener("submit", function (e) { e.preventDefault(); next(); });
    form.addEventListener("input", function (e) { if (e.target.classList) e.target.classList.remove("bad"); save(); });
    form.addEventListener("change", function (e) {
      save();
      var p = $(".car-err", body); if (p && !p.hidden) err("");
      var q = e.target.closest && e.target.closest(".car-q"); if (q) q.classList.remove("miss");
    });
    var back = $("[data-back]", body);
    if (back) back.addEventListener("click", function () { goStep(state.step - 1); });
    $$("[data-goto]", body).forEach(function (b) {
      b.addEventListener("click", function () { goStep(Number(b.getAttribute("data-goto"))); });
      b.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); goStep(Number(b.getAttribute("data-goto"))); } });
    });
    if (s === 3) startTest();
    if (s === 5) bindFiles();
    bindChoices();
  }
  // move to another step without losing anything typed (all answers stay in the draft)
  function goStep(n, field) {
    collect(); save();
    if (state.sub && n < state.step) state.sub = null;   // answers may change: they are saved again on submit
    state.step = n; render(); top();
    if (field) focusField(field);
  }
  function collect() {
    $$("[data-r]", body).forEach(function (el) { state.rapid[el.getAttribute("data-r")] = el.value; });
    $$(".car-q[data-q]", body).forEach(function (fs) { var q = findQ(fs.getAttribute("data-q")); if (q) readQ(fs, q); });
  }
  function focusField(field) {
    setTimeout(function () {
      var el = field.indexOf("q:") === 0 ? $('[data-q="' + field.slice(2) + '"]', body) : $('[data-k="' + field + '"]', body);
      if (!el) return;
      if (el.classList.contains("car-q")) el.classList.add("miss"); else el.classList.add("bad");
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      var f = el.matches("input,select,textarea") ? el : $("input,textarea", el); if (f) f.focus({ preventScroll: true });
    }, 350);
  }
  function top() { box.scrollIntoView({ behavior: "smooth", block: "start" }); }
  function err(text) { var p = $(".car-err", body); p.hidden = !text; p.textContent = text || ""; if (text) p.scrollIntoView({ behavior: "smooth", block: "center" }); }
  // a clear pop-up for problems the candidate must see (file refused, time over, ...)
  function popup(title, text, btn) {
    var old = document.getElementById("carPop"); if (old) old.remove();
    var m = document.createElement("div"); m.id = "carPop"; m.className = "car-pop";
    m.innerHTML = '<div class="car-pop-in" role="alertdialog" aria-modal="true" aria-labelledby="carPopT"><b id="carPopT">' + esc(title) + "</b><p>" + esc(text) +
      '</p><button type="button" class="btn btn-p">' + esc(btn || "OK") + "</button></div>";
    document.body.appendChild(m);
    var b = m.querySelector("button"); b.focus();
    m.addEventListener("click", function (e) { if (e.target === m || e.target === b) m.remove(); });
    document.addEventListener("keydown", function k(e) { if (e.key === "Escape") { m.remove(); document.removeEventListener("keydown", k); } });
  }

  function jobInfo() {
    function ul(a) { return "<ul>" + a.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul>"; }
    return '<details class="car-jd" open><summary>About this role</summary><p>' + esc(JOB.summary) + "</p>" +
      '<div class="car-jd-cols"><div><h4>What you will do</h4>' + ul(JOB.responsibilities) + "</div><div><h4>What we look for</h4>" + ul(JOB.requirements) + "</div></div>" +
      (JOB.salary_note ? '<p class="muted">Salary: ' + esc(JOB.salary_note) + "</p>" : "") + "</details>";
  }

  function field(k, label, attrs, full, hint) {
    return '<div class="field' + (full ? " full" : "") + '"><label for="c-' + k + '">' + label + '</label><input id="c-' + k + '" data-k="' + k + '" value="' + esc(val(k)) + '" ' + (attrs || "") + ">" +
      (hint ? '<small class="car-hint">' + hint + "</small>" : "") + "</div>";
  }
  function stepAbout() {
    return '<h2 class="h3">Tell us about yourself</h2><div class="form">' +
      field("name", "Full name", 'autocomplete="name" required maxlength="80"') +
      field("email", "Email", 'type="email" autocomplete="email" required maxlength="160"') +
      field("phone", "Mobile number", 'inputmode="tel" autocomplete="tel" required maxlength="16" placeholder="10-digit mobile"') +
      field("city", "Current city", 'autocomplete="address-level2" required maxlength="80"') +
      field("current_company", "Current / last company (if any)", 'maxlength="120" autocomplete="organization"') +
      field("linkedin", "LinkedIn profile (optional)", 'type="url" maxlength="300" placeholder="https://www.linkedin.com/in/…"') +
      '<div style="position:absolute;left:-9999px" aria-hidden="true"><input data-k="website" tabindex="-1" autocomplete="off"></div></div>';
  }
  function stepEdu() {
    var q = QUALS.map(function (x) { return "<option" + (val("qualification") === x ? " selected" : "") + ">" + esc(x) + "</option>"; }).join("");
    return '<h2 class="h3">Education</h2><div class="form">' +
      '<div class="field"><label for="c-qualification">Highest qualification</label><select id="c-qualification" data-k="qualification" required><option value="">Choose</option>' + q + "</select></div>" +
      field("degree", "Degree / course", 'maxlength="120" placeholder="e.g. BBA, B.Com, MBA (HR)"') +
      field("institute", "College / university", 'maxlength="160"') +
      field("passing_year", "Passing year", 'type="number" min="1970" max="2030" inputmode="numeric"') +
      field("grade", "Grade / percentage", 'required maxlength="30" placeholder="e.g. 72% or 7.8 CGPA"', true) +
      '</div><h2 class="h3" style="margin-top:22px">Experience and salary</h2><div class="form">' +
      field("total_exp", "Total experience (years)", 'type="number" min="0" max="45" step="0.5" required inputmode="decimal"', false, "0 if you are a fresher") +
      field("relevant_exp", "Experience in this kind of role (years)", 'type="number" min="0" max="45" step="0.5" required inputmode="decimal"') +
      field("current_ctc", "Current salary (₹ lakh per year)", 'type="number" min="0" max="500" step="0.1" required inputmode="decimal"', false, "e.g. 3.6 = ₹3.6 lakh a year · 0 if not working") +
      field("expected_ctc", "Expected salary (₹ lakh per year)", 'type="number" min="0" max="500" step="0.1" required inputmode="decimal"') +
      field("notice_days", "Notice period (days)", 'type="number" min="0" max="180" required inputmode="numeric"', true, "0 if you can join now") + "</div>";
  }

  // ---------- questions
  function qHtml(q, i) {
    var a = state.answers[q.id], id = "q-" + q.id, h = '<fieldset class="car-q" data-q="' + q.id + '"><legend><span>' + (i + 1) + ".</span> " + esc(q.q) +
      (q.type === "url" ? ' <em class="muted">(optional)</em>' : "") + "</legend>";
    if (q.type === "yesno") {
      var v = a && a.v;
      h += '<div class="car-pills">' + ["yes", "no"].map(function (o) {
        return '<label class="pill"><input type="radio" name="' + id + '" value="' + o + '"' + (v === o ? " checked" : "") + "><span>" + (o === "yes" ? "Yes" : "No") + "</span></label>";
      }).join("") + "</div>";
      if (q.detail) h += '<div class="field car-detail"' + (v === "yes" ? "" : " hidden") + '><input data-detail placeholder="' + esc(q.detail) + '" maxlength="300" value="' + esc(a && a.detail || "") + '"></div>';
    } else if (q.type === "select" || q.type === "multi") {
      var multi = q.type === "multi";
      h += '<div class="car-pills">' + q.options.map(function (o) {
        var on = multi ? (a || []).indexOf(o) >= 0 : a === o;
        return '<label class="pill"><input type="' + (multi ? "checkbox" : "radio") + '" name="' + id + '" value="' + esc(o) + '"' + (on ? " checked" : "") + "><span>" + esc(o) + "</span></label>";
      }).join("") + "</div>" + (multi ? '<small class="car-hint">Pick all that apply</small>' : "");
    } else if (q.type === "number") {
      h += '<div class="field"><input type="number" inputmode="numeric" min="' + (q.min || 0) + '" max="' + (q.max || "") + '" value="' + esc(a == null ? "" : a) + '" data-plain></div>';
    } else if (q.type === "long") {
      h += '<div class="field"><textarea maxlength="1500" data-plain>' + esc(a || "") + "</textarea></div>";
    } else {
      h += '<div class="field"><input ' + (q.type === "url" ? 'type="url" placeholder="https://…"' : "") + ' maxlength="300" value="' + esc(a || "") + '" data-plain></div>';
    }
    return h + "</fieldset>";
  }
  function stepScreen() {
    var all = FORM.common.concat(FORM.questions);
    return '<h2 class="h3">A few questions</h2><p class="muted">The last part of this section is about the ' + esc(JOB.title) + " role.</p>" +
      '<div class="car-qs">' + all.map(qHtml).join("") + "</div>";
  }
  function bindChoices() {
    $$(".car-q", body).forEach(function (fs) {
      var id = fs.getAttribute("data-q"), q = findQ(id);
      if (!q) return;
      fs.addEventListener("change", function () { readQ(fs, q); save(); });
      fs.addEventListener("input", function () { readQ(fs, q); });
    });
  }
  function findQ(id) {
    var all = FORM.common.concat(FORM.questions);
    for (var i = 0; i < all.length; i++) if (all[i].id === id) return all[i];
    return null;
  }
  function readQ(fs, q) {
    if (q.type === "yesno") {
      var c = $("input[type=radio]:checked", fs), d = $("[data-detail]", fs);
      var v = c ? c.value : null;
      if (d) d.parentNode.hidden = v !== "yes";
      state.answers[q.id] = v ? { v: v, detail: d ? d.value : "" } : null;
    } else if (q.type === "select") {
      var r = $("input:checked", fs); state.answers[q.id] = r ? r.value : null;
    } else if (q.type === "multi") {
      state.answers[q.id] = $$("input:checked", fs).map(function (x) { return x.value; });
    } else {
      var p = $("[data-plain]", fs); state.answers[q.id] = p.value;
    }
  }

  // ---------- English test: 5 minutes on the server's clock; over time = the test starts again
  function stepTest() {
    if (state.testResult) {
      return '<h2 class="h3">English test</h2><div class="car-testdone">' + ICON.check + "<div><b>Test completed</b><span>Finished in " + clock(state.grammarSeconds || 0) +
        ". Answers cannot be changed after the test.</span></div></div>";
    }
    return '<h2 class="h3">English test</h2><p class="muted">' + FORM.grammar.length + " short questions. You have <b>5 minutes</b>. Answer on your own, without searching. " +
      "If time runs out, the answers are cleared and the test starts again.</p>" +
      '<div class="car-timer" aria-live="off"><span>' + ICON.clock + '</span><b id="carTime">5:00</b><small>left</small></div><div class="car-qs">' +
      FORM.grammar.map(function (g, i) {
        return '<fieldset class="car-q car-mcq" data-g="' + g.id + '"><legend><span>' + (i + 1) + ".</span> " + esc(g.q) + '</legend><div class="car-opts">' +
          g.options.map(function (o, j) {
            return '<label class="opt"><input type="radio" name="g-' + g.id + '" value="' + j + '"' + (state.grammar[g.id] === j ? " checked" : "") + "><span><i>" + "ABCD"[j] + "</i>" + esc(o) + "</span></label>";
          }).join("") + "</div></fieldset>";
      }).join("") + "</div>";
  }
  function clock(sec) { sec = Math.max(0, Math.round(sec)); return Math.floor(sec / 60) + ":" + ("0" + (sec % 60)).slice(-2); }
  var timer = null, testEnd = 0;
  function startTest() {
    clearInterval(timer);
    if (state.testResult) return;
    $$(".car-mcq", body).forEach(function (fs) {
      fs.addEventListener("change", function () { var c = $("input:checked", fs); state.grammar[fs.getAttribute("data-g")] = Number(c.value); save(); });
    });
    var t = $("#carTime");
    postJSON("/careers/test/start", { job: JOB.code, token: state.testToken || "" }).then(function (d) {
      if (d.token !== state.testToken) { state.grammar = {}; $$(".car-mcq input:checked", body).forEach(function (i) { i.checked = false; }); }
      state.testToken = d.token; save();
      testEnd = Date.now() + (d.started + d.limit - d.now) * 1000;
      function tick() {
        if (!document.body.contains(t)) { clearInterval(timer); return; }
        var left = (testEnd - Date.now()) / 1000;
        t.textContent = clock(left); t.parentNode.classList.toggle("low", left < 60);
        if (left <= 0) { clearInterval(timer); timeOver(); }
      }
      tick(); timer = setInterval(tick, 500);
    }).catch(function (e) { err(e.message); });
  }
  function timeOver() {
    state.testToken = ""; state.grammar = {}; save();
    popup("Time is over", "The English test has a 5-minute limit. Your test answers were cleared and the test starts again now.", "Start again");
    render(); top();
  }
  function submitTest() {
    var btn = $("button[type=submit]", body); btn.disabled = true;
    return postJSON("/careers/test/submit", { job: JOB.code, token: state.testToken, grammar: state.grammar }).then(function (d) {
      clearInterval(timer);
      state.testResult = d.result; state.grammarSeconds = d.seconds; save();
      btn.disabled = false; return true;
    }).catch(function (e) {
      btn.disabled = false;
      if (e.status === 410) { timeOver(); return false; }
      err(e.message); return false;
    });
  }
  function postJSON(path, data) {
    return fetch(API + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) { var e = new Error(d.detail || "Something went wrong (" + r.status + ")."); e.status = r.status; throw e; }
        return d;
      });
    });
  }

  // ---------- rapid round + assignment
  function stepRapid() {
    var a = val("assignment");
    return '<h2 class="h3">Rapid round</h2><p class="muted">Short answers, one or two lines each.</p><div class="car-qs">' +
      FORM.rapid.map(function (r, i) {
        return '<div class="field car-rapid"><label for="r-' + r.id + '"><span>' + (i + 1) + ".</span> " + esc(r.q) + '</label><input id="r-' + r.id + '" data-r="' + r.id + '" maxlength="300" value="' + esc(state.rapid[r.id] || "") + '"></div>';
      }).join("") + '</div><h2 class="h3" style="margin-top:22px">Assignment</h2><div class="car-assign"><p>' + esc(FORM.assignment) + "</p></div>" +
      '<div class="field"><label for="c-assignment">Your answer</label><textarea id="c-assignment" data-k="assignment" maxlength="4000" rows="9">' + esc(a) + "</textarea>" +
      '<small class="car-hint"><span id="carCount">' + a.length + "</span> / 4000 characters · at least a few lines</small></div>";
  }

  // ---------- video + CV
  function stepFiles() {
    var cv = state.cv;
    return '<h2 class="h3">Video introduction (1 minute)</h2><p class="muted">Tell us who you are, what you have done and why this role. Look at the camera and speak clearly. You can delete it and record again.</p>' +
      '<div class="car-video"><video id="carVid" playsinline></video><div class="car-vid-empty" id="carVidEmpty">' + ICON.cam + "<span>No video yet</span></div>" +
      '<div class="car-rec" id="carRec" hidden><i></i><b id="carRecTime">1:00</b></div></div>' +
      '<div class="car-vbtns" id="carVBtns"></div><input type="file" id="carVidFile" accept="video/mp4,video/quicktime,video/webm,video/*" capture="user" hidden>' +
      '<h2 class="h3" style="margin-top:24px">Your CV</h2><p class="muted">PDF or Word (.docx), up to 5 MB. Files with macros, scripts or passwords are not accepted.</p>' +
      '<div class="car-file" id="carCv">' + (cv ? cvChip(cv) : '<label class="btn btn-g"><input type="file" id="carCvFile" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" hidden>' + ICON.up + " Choose CV</label>") + "</div>" +
      '<label class="car-consent"><input type="checkbox" data-k="consent"' + (val("consent") ? " checked" : "") + '><span>I confirm the details are true. Agile Tech Experts may store my application, video and CV for hiring and contact me about it, as described in the <a href="' + esc(box.getAttribute("data-privacy")) + '" target="_blank" rel="noopener">privacy policy</a>.</span></label>' +
      '<div class="car-robot" id="carRobot"></div>' +
      '<div class="car-upload" id="carUp" hidden><div class="car-up-bar"><i id="carUpBar"></i></div><span id="carUpText">Uploading…</span></div>';
  }
  function cvChip(f) { return '<div class="car-chip">' + ICON.check + "<span>" + esc(f.name) + " · " + mb(f.size) + '</span><button type="button" class="btn btn-g btn-sm" data-cvdel>Remove</button></div>'; }

  var stream = null, recorder = null, chunks = [], recTimer = null, recStart = 0;
  function bindFiles() {
    showVideo();
    drawRobot();
    bindFilesCv();
    bindCvDel();
    $("#carVidFile").addEventListener("change", onVideoFile);
  }
  // the CV is checked on the server as soon as it is chosen, so a bad file is reported at once
  function bindFilesCv() {
    var cvInput = $("#carCvFile");
    if (!cvInput) return;
    cvInput.addEventListener("change", function () {
      var f = cvInput.files[0]; cvInput.value = ""; if (!f) return;
      if (!/\.(pdf|docx)$/i.test(f.name)) { popup("This CV cannot be used", "CV must be a PDF or a Word .docx file. Old .doc files: open in Word and save as PDF."); return; }
      if (f.size > CV_MAX) { popup("CV is too large", "Your CV is " + mb(f.size) + ". The limit is 5 MB. Save it as PDF (or with smaller pictures) and choose it again."); return; }
      err("");
      var box = $("#carCv"), keep = box.innerHTML;
      box.innerHTML = '<div class="car-chip">' + ICON.up + "<span>Checking " + esc(f.name) + "...</span></div>";
      fetch(API + "/careers/check-cv", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: f }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          if (!r.ok) throw new Error(d.detail || (r.status === 413 ? "Your CV is larger than 5 MB." : "This file could not be checked (" + r.status + ")."));
          state.cv = f; box.innerHTML = cvChip(f); bindCvDel();
        });
      }).catch(function (e) {
        box.innerHTML = keep; bindFilesCv();
        popup("This CV cannot be used", e.message);
      });
    });
  }
  function onVideoFile() {
    var f = this.files[0]; this.value = ""; if (!f) return;
    if (f.size > VIDEO_MAX) { popup("Video is too large", "Your video is " + mb(f.size) + ". The limit is 95 MB. Record a shorter one, or record here in the browser."); return; }
    var probe = document.createElement("video"); probe.preload = "metadata";
    probe.onloadedmetadata = function () {
      URL.revokeObjectURL(probe.src);
      if (isFinite(probe.duration) && probe.duration > VIDEO_SECONDS + 15) { popup("Video is too long", "Your video is " + Math.round(probe.duration) + " seconds. Please keep it to about 1 minute."); return; }
      if (isFinite(probe.duration) && probe.duration < 5) { popup("Video is too short", "Please record about 1 minute about yourself."); return; }
      err(""); setVideo(f, f.name);
    };
    probe.onerror = function () { popup("This video cannot be played", "Please upload an MP4, MOV or WebM video, or record here in the browser."); };
    probe.src = URL.createObjectURL(f);
  }
  // Browser-recorded WebM has no duration in its header: jump to the end once so the player learns it.
  function fixDuration(v) {
    if (!v) return;
    v.addEventListener("loadedmetadata", function () {
      if (v.duration !== Infinity) return;
      v.addEventListener("durationchange", function back() { if (v.duration !== Infinity) { v.removeEventListener("durationchange", back); v.currentTime = 0; } });
      v.currentTime = 1e101;
    });
  }
  function bindCvDel() {
    var d = $("[data-cvdel]", body);
    if (d) d.addEventListener("click", function () { state.cv = null; render(); });
  }
  function setVideo(blob, name) {
    if (state.video && state.video.url) URL.revokeObjectURL(state.video.url);
    state.video = { blob: blob, name: name, url: URL.createObjectURL(blob), size: blob.size };
    showVideo();
    fixDuration($("#carVid"));
  }
  function showVideo() {
    var v = $("#carVid"), empty = $("#carVidEmpty"), btns = $("#carVBtns");
    if (!v) return;
    var canRec = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
    if (recorder && recorder.state === "recording") {
      btns.innerHTML = '<button type="button" class="btn btn-d" data-v="stop">Stop recording</button>';
    } else if (state.video) {
      v.srcObject = null; v.muted = false; v.src = state.video.url; v.controls = true; v.hidden = false; empty.hidden = true;
      btns.innerHTML = '<span class="car-chip">' + ICON.check + "<span>Video ready · " + mb(state.video.size) + "</span></span>" +
        '<button type="button" class="btn btn-g btn-sm" data-v="del">Delete and redo</button>';
    } else {
      v.hidden = true; empty.hidden = false;
      btns.innerHTML = (canRec ? '<button type="button" class="btn btn-p" data-v="rec">' + ICON.cam + " Record now (1 min)</button>" : "") +
        '<button type="button" class="btn btn-g" data-v="file">' + ICON.up + " Upload a video</button>";
    }
    btns.onclick = function (e) {
      var b = e.target.closest("[data-v]"); if (!b) return;
      var a = b.getAttribute("data-v");
      if (a === "rec") record();
      if (a === "stop") stopRec();
      if (a === "file") $("#carVidFile").click();
      if (a === "del") { if (state.video) URL.revokeObjectURL(state.video.url); state.video = null; showVideo(); }
    };
  }
  function pickMime() {
    var c = ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm", "video/mp4;codecs=avc1,mp4a", "video/mp4"];
    for (var i = 0; i < c.length; i++) if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(c[i])) return c[i];
    return "";
  }
  function record() {
    err("");
    navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "user" }, audio: { echoCancellation: true, noiseSuppression: true } })
      .then(function (s) {
        stream = s;
        var v = $("#carVid"); v.src = ""; v.srcObject = s; v.muted = true; v.controls = false; v.hidden = false; $("#carVidEmpty").hidden = true; v.play();
        var mime = pickMime();
        recorder = new MediaRecorder(s, mime ? { mimeType: mime, videoBitsPerSecond: 1200000, audioBitsPerSecond: 64000 } : undefined);
        chunks = [];
        recorder.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
        recorder.onstop = function () {
          clearInterval(recTimer); $("#carRec").hidden = true;
          stream.getTracks().forEach(function (t) { t.stop(); });
          var type = (recorder.mimeType || "video/webm").split(";")[0];
          setVideo(new Blob(chunks, { type: type }), "intro." + (type.indexOf("mp4") >= 0 ? "mp4" : "webm"));
        };
        recorder.start(1000);
        recStart = Date.now();
        var r = $("#carRec"); r.hidden = false;
        recTimer = setInterval(function () {
          var left = VIDEO_SECONDS - Math.floor((Date.now() - recStart) / 1000);
          $("#carRecTime").textContent = "0:" + ("0" + Math.max(left, 0)).slice(-2);
          if (left <= 0) stopRec();
        }, 250);
        showVideo();
      })
      .catch(function (e) {
        err(e && e.name === "NotAllowedError" ? "Camera or microphone permission was refused. Allow it in the browser, or use “Upload a video”." :
          "Could not open the camera (" + (e && e.message || e) + "). Use “Upload a video” instead.");
      });
  }
  function stopRec() { if (recorder && recorder.state === "recording") recorder.stop(); }

  // ---------- steps: check and move on
  function readFields() { $$("[data-k]", body).forEach(function (el) { state.fields = state.fields || {}; state.fields[el.getAttribute("data-k")] = el.type === "checkbox" ? el.checked : el.value; }); }
  function check() {
    readFields();
    var f = state.fields || {}, s = state.step;
    function num(k) { return f[k] === "" || f[k] == null ? NaN : Number(f[k]); }
    if (s === 0) {
      if ((f.name || "").trim().length < 2) return "Enter your full name.";
      if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test((f.email || "").trim())) return "Enter a valid email address.";
      var d = (f.phone || "").replace(/\D/g, ""); if (d.length === 12 && d.indexOf("91") === 0) d = d.slice(2);
      if (!/^[6-9]\d{9}$/.test(d)) return "Enter a valid 10-digit mobile number.";
      if ((f.city || "").trim().length < 2) return "Enter your current city.";
      if (f.linkedin && !/^https?:\/\//.test(f.linkedin.trim())) return "LinkedIn link must start with https://";
    }
    if (s === 1) {
      if (!f.qualification) return "Choose your highest qualification.";
      if (!(f.grade || "").trim()) return "Enter your grade or percentage.";
      var nums = [["total_exp", "total experience"], ["relevant_exp", "experience in this kind of role"], ["current_ctc", "current salary (0 if not working)"],
        ["expected_ctc", "expected salary"], ["notice_days", "notice period (0 if you can join now)"]];
      for (var i = 0; i < nums.length; i++) if (isNaN(num(nums[i][0])) || num(nums[i][0]) < 0) return "Enter your " + nums[i][1] + ".";
    }
    if (s === 2) {
      var all = FORM.common.concat(FORM.questions);
      for (var j = 0; j < all.length; j++) {
        var q = all[j], a = state.answers[q.id];
        var empty = q.type === "url" ? false : q.type === "yesno" ? !(a && a.v) : q.type === "multi" ? !(a && a.length) : a == null || String(a).trim() === "";
        if (empty) { var fs = $('[data-q="' + q.id + '"]', body); if (fs) fs.classList.add("miss"); return "Answer question " + (j + 1) + ": " + q.q; }
      }
    }
    if (s === 3 && !state.testResult) {
      for (var g = 0; g < FORM.grammar.length; g++) if (state.grammar[FORM.grammar[g].id] == null) return "Answer question " + (g + 1) + " of the English test.";
    }
    if (s === 4) {
      $$("[data-r]", body).forEach(function (el) { state.rapid[el.getAttribute("data-r")] = el.value; });
      for (var r = 0; r < FORM.rapid.length; r++) if ((state.rapid[FORM.rapid[r].id] || "").trim().length < 2) return "Answer rapid-round question " + (r + 1) + ".";
      if ((f.assignment || "").trim().length < 80) return "Write the assignment (at least a few lines).";
    }
    if (s === 5) {
      if (!state.video) return "Add your 1-minute video introduction.";
      if (!state.cv) return "Upload your CV.";
      if (!f.consent) return "Please tick the confirmation box.";
      if (!state.sub && !state.captcha) return "Please tick \"I am not a robot\".";
    }
    return "";
  }
  function next() {
    collect();
    var e = check();
    if (e) { err(e); return; }
    err(""); save();
    if (state.step === 3 && !state.testResult) {
      submitTest().then(function (ok) { if (ok) { state.step++; render(); top(); } });
      return;
    }
    if (state.step < STEPS.length - 1) { state.step++; render(); top(); return; }
    submit();
  }
  body.addEventListener("input", function (e) {
    if (e.target.id === "c-assignment") { var c = $("#carCount"); if (c) c.textContent = e.target.value.length; }
    if (e.target.hasAttribute && e.target.hasAttribute("data-r")) state.rapid[e.target.getAttribute("data-r")] = e.target.value;
  });

  // ---------- "I am not a robot": Cloudflare Turnstile when the server has keys, else a built-in check
  var ROBOT = null;
  function loadRobot() {
    state.captcha = "";
    getJSON("/careers/challenge").then(function (d) { ROBOT = d; drawRobot(); }).catch(function () { ROBOT = null; drawRobot(); });
  }
  function drawRobot() {
    var rb = $("#carRobot"); if (!rb) return;
    if (state.sub) { rb.innerHTML = ""; return; }
    if (!ROBOT) { rb.innerHTML = '<div class="car-robot-in"><span>Robot check could not load. Refresh the page.</span></div>'; return; }
    if (ROBOT.provider === "turnstile") {
      rb.innerHTML = '<div id="carTs"></div>';
      var go = function () {
        try {
          window.turnstile.render("#carTs", { sitekey: ROBOT.site_key, theme: "light",
            callback: function (t) { state.captcha = t; err(""); }, "expired-callback": function () { state.captcha = ""; },
            "error-callback": function () { state.captcha = ""; } });
        } catch (e) { /* not ready */ }
      };
      if (window.turnstile) go();
      else if (!document.getElementById("cf-ts")) {
        var sc = document.createElement("script"); sc.id = "cf-ts"; sc.async = true;
        sc.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"; sc.onload = go;
        document.head.appendChild(sc);
      } else document.getElementById("cf-ts").addEventListener("load", go);
      return;
    }
    var done = !!state.captcha;
    rb.innerHTML = '<button type="button" class="car-robot-in' + (done ? " ok" : "") + '" id="carRobotBtn" aria-pressed="' + done + '">' +
      '<i class="car-robot-box">' + (done ? ICON.check : "") + '</i><span>' + (done ? "Verified" : "I am not a robot") + '</span>' +
      '<small>Agile security check</small></button>';
    if (!done) $("#carRobotBtn").addEventListener("click", solveRobot);
  }
  function solveRobot() {
    var b = $("#carRobotBtn"); if (!b || b.classList.contains("busy")) return;
    b.classList.add("busy"); b.querySelector("span").textContent = "Checking…";
    var salt = ROBOT.salt, bits = ROBOT.bits, nonce = 0;
    function zeros(h) { var n = 0; for (var i = 0; i < 8; i++) { var w = h[i] >>> 0; if (w === 0) { n += 32; continue; } return n + Math.clz32(w); } return n; }
    (function chunk() {
      var end = nonce + 4000;
      for (; nonce < end; nonce++) {
        if (zeros(sha256(salt + nonce)) >= bits) {
          state.captcha = ROBOT.challenge + "." + nonce; err("");
          setTimeout(drawRobot, 250); return;
        }
      }
      setTimeout(chunk, 0);
    })();
  }
  // SHA-256 of a short ASCII string (enough for the robot check)
  var K256 = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
  var W256 = new Array(64);
  function sha256(str) {
    var bytes = [], i; for (i = 0; i < str.length; i++) bytes.push(str.charCodeAt(i) & 255);
    var bitLen = bytes.length * 8; bytes.push(0x80); while (bytes.length % 64 !== 56) bytes.push(0);
    for (i = 7; i >= 0; i--) bytes.push(i > 3 ? 0 : (bitLen >>> (i * 8)) & 255);
    var h = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
    for (var o = 0; o < bytes.length; o += 64) {
      var w = W256, t;
      for (t = 0; t < 16; t++) w[t] = (bytes[o + t * 4] << 24) | (bytes[o + t * 4 + 1] << 16) | (bytes[o + t * 4 + 2] << 8) | bytes[o + t * 4 + 3];
      for (t = 16; t < 64; t++) {
        var x = w[t - 15], y = w[t - 2];
        var s0 = ((x >>> 7) | (x << 25)) ^ ((x >>> 18) | (x << 14)) ^ (x >>> 3);
        var s1 = ((y >>> 17) | (y << 15)) ^ ((y >>> 19) | (y << 13)) ^ (y >>> 10);
        w[t] = (w[t - 16] + s0 + w[t - 7] + s1) | 0;
      }
      var a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
      for (t = 0; t < 64; t++) {
        var S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
        var t1 = (hh + S1 + ((e & f) ^ (~e & g)) + K256[t] + w[t]) | 0;
        var S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
        var t2 = (S0 + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        hh = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      h[0] = (h[0] + a) | 0; h[1] = (h[1] + b) | 0; h[2] = (h[2] + c) | 0; h[3] = (h[3] + d) | 0;
      h[4] = (h[4] + e) | 0; h[5] = (h[5] + f) | 0; h[6] = (h[6] + g) | 0; h[7] = (h[7] + hh) | 0;
    }
    return h;
  }

  // ---------- submit: answers, then CV, then video, then finish
  function payload() {
    var f = state.fields || {};
    function n(k) { return f[k] === "" || f[k] == null ? null : Number(f[k]); }
    return {
      job: JOB.code, name: f.name || "", email: f.email || "", phone: f.phone || "", city: f.city || "", current_company: f.current_company || "",
      linkedin: f.linkedin || "", qualification: f.qualification || "", degree: f.degree || "", institute: f.institute || "",
      passing_year: n("passing_year"), grade: f.grade || "", total_exp: n("total_exp"), relevant_exp: n("relevant_exp"),
      current_ctc: n("current_ctc"), expected_ctc: n("expected_ctc"), notice_days: n("notice_days") == null ? null : Math.round(n("notice_days")),
      answers: state.answers, grammar: {}, test_result: state.testResult || "", rapid: state.rapid,
      assignment: f.assignment || "", consent: !!f.consent, website: f.website || "", captcha: state.captcha || ""
    };
  }
  function put(url, blob, label, from, to) {
    return new Promise(function (ok, bad) {
      var x = new XMLHttpRequest();
      x.open("PUT", url);
      x.setRequestHeader("Content-Type", "application/octet-stream");
      x.upload.onprogress = function (e) { if (e.lengthComputable) progress(from + (to - from) * e.loaded / e.total, label); };
      x.onload = function () {
        var d = {}; try { d = JSON.parse(x.responseText); } catch (e) { /* not json */ }
        if (x.status >= 200 && x.status < 300) ok(d); else bad(new Error(d.detail || (x.status === 413 ? "File is too large." : "Upload failed (" + x.status + ").")));
      };
      x.onerror = function () { bad(new Error("Network problem during upload. Check your connection and press Submit again.")); };
      x.send(blob);
    });
  }
  function progress(pct, text) { $("#carUp").hidden = false; $("#carUpBar").style.width = Math.round(pct) + "%"; $("#carUpText").textContent = text + " " + Math.round(pct) + "%"; }
  var sending = false;
  function submit() {
    if (sending) return;
    sending = true;
    var btn = $("[data-submit]", body); btn.disabled = true;
    progress(2, "Saving your answers…");
    var ref, token;
    // a retry after a failed upload reuses the saved answers instead of saving them twice
    var saved = state.sub ? Promise.resolve(state.sub) :
      fetch(API + "/careers/apply", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload()) })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) {
          if (!r.ok) { var ex = new Error(d.detail || "Could not submit (" + r.status + ")."); ex.step = r.headers.get("X-Form-Step"); ex.field = r.headers.get("X-Form-Field"); throw ex; }
          return d; }); });
    saved
      .then(function (d) {
        state.sub = d; ref = d.ref; token = d.token;
        var base = API + "/careers/apply/" + encodeURIComponent(ref) + "/";
        return put(base + "cv?token=" + encodeURIComponent(token), state.cv, "Uploading CV…", 5, 15)
          .then(function () { return put(base + "video?token=" + encodeURIComponent(token), state.video.blob, "Uploading video…", 15, 96); })
          .then(function () { progress(98, "Finishing…"); return fetch(base + "finish?token=" + encodeURIComponent(token), { method: "POST" }); })
          .then(function (r) { return r.json().then(function (d) { if (!r.ok) throw new Error(d.detail || "Could not finish."); return d; }); });
      })
      .then(function (d) {
        try { localStorage.removeItem(DRAFT_KEY); } catch (e) { /* ignore */ }
        body.innerHTML = '<div class="car-done">' + ICON.check + "<h2 class=\"h2\">Application submitted</h2><p>Thank you, " + esc((state.fields || {}).name || "") +
          ". Your reference number is <b>" + esc(d.ref) + "</b>.</p><p class=\"muted\">We have sent a confirmation to your email. If your profile is shortlisted, our HR team will contact you.</p>" +
          '<a class="btn btn-g" href="' + esc(box.getAttribute("data-careers")) + '">See other openings</a></div>';
        top();
      })
      .catch(function (e) {
        sending = false; btn.disabled = false; $("#carUp").hidden = true;
        if (!state.sub) { state.captcha = ""; loadRobot(); }   // a used or rejected robot check cannot be sent again
        if (e.step != null && e.step !== "" && Number(e.step) !== state.step) {
          var to = Number(e.step);
          if (to === 3) { state.testResult = ""; state.testToken = ""; state.grammar = {}; }
          goStep(to, e.field || "");
          setTimeout(function () { err(e.message); }, 50);
          popup("Please check this part", e.message + " Everything else you filled is kept.", "Fix it");
          return;
        }
        if (e.field) focusField(e.field);
        err(e.message);
        popup("Could not submit yet", e.message + " Nothing you filled is lost. Fix it and press Submit again.");
      });
  }
})();
