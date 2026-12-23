/* Agile Tech Expert - staff portal: Hiring (applications), Job posts and Rights. Loaded by admin.js. */
(function () {
  "use strict";
  var K = null;
  var STATUS = { new: "New", shortlisted: "Shortlisted", interview: "Interview", selected: "Selected", on_hold: "On hold", rejected: "Rejected" };
  var STATUS_CLS = { new: "", shortlisted: "good", interview: "voice", selected: "good", on_hold: "warn", rejected: "bad" };
  var JOB_CLS = { open: "good", paused: "warn", filled: "voice", closed: "off" };

  function has(p) { return K.me.perms && K.me.perms.indexOf(p) >= 0; }
  function pill(text, cls) { return '<span class="pill ' + (cls || "") + '">' + K.esc(text) + "</span>"; }
  function stars(n, id) {
    var h = '<span class="stars"' + (id ? ' data-stars="' + id + '"' : "") + ">";
    for (var i = 1; i <= 5; i++) h += "<i" + (id ? ' data-star="' + i + '" role="button" tabindex="0" aria-label="' + i + ' star"' : "") + ' class="' + (i <= (n || 0) ? "on" : "") + '">★</i>';
    return h + "</span>";
  }
  function lpa(n) { return n == null ? "—" : Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " L"; }
  function engCls(s, t) { var r = t ? s / t : 0; return r >= 0.75 ? "good" : r >= 0.5 ? "warn" : "bad"; }
  // Browser-recorded WebM has no duration in its header: jump to the end once so the player learns it.
  function fixDuration(v) {
    if (!v) return;
    v.addEventListener("loadedmetadata", function () {
      if (v.duration !== Infinity) return;
      v.addEventListener("durationchange", function back() { if (v.duration !== Infinity) { v.removeEventListener("durationchange", back); v.currentTime = 0; } });
      v.currentTime = 1e101;
    });
  }
  function drawerBox() { return document.getElementById("convDrawer"); }

  // ================================================================ applications
  var F = { job: "", status: "", q: "", sort: "new" };
  function applications(sub) {
    var m = K.main;
    K.loading();
    K.get("/hr/jobs").then(function (jd) {
      var opts = jd.jobs.map(function (j) { return '<option value="' + K.esc(j.code) + '"' + (F.job === j.code ? " selected" : "") + ">" + K.esc(j.code + " · " + j.title) + "</option>"; }).join("");
      m.innerHTML = K.head("Hiring", "Applications from the careers page. Open one to see the answers, English test, video and CV.") +
        '<div class="kpis" id="hk"></div><div class="bar"><select id="hj"><option value="">All positions</option>' + opts + "</select>" +
        '<select id="hs"><option value="">All statuses</option>' + Object.keys(STATUS).map(function (s) { return '<option value="' + s + '"' + (F.status === s ? " selected" : "") + ">" + STATUS[s] + "</option>"; }).join("") + "</select>" +
        '<select id="ho"><option value="new">Newest first</option><option value="old">Oldest first</option><option value="english">Best English score</option><option value="exp">Most experience</option><option value="salary">Lowest expected salary</option></select>' +
        '<input type="search" id="hq" placeholder="Search name, phone, email, city, reference" value="' + K.esc(F.q) + '"><button class="abtn g" id="hcsv" type="button">Download CSV</button></div>' +
        '<div class="tblw"><table class="tbl" id="ht"></table></div>';
      document.getElementById("ho").value = F.sort;
      function load() {
        document.getElementById("ht").innerHTML = '<tr><td class="empty">Loading…</td></tr>';
        K.get("/hr/applications?job=" + encodeURIComponent(F.job) + "&status=" + F.status + "&sort=" + F.sort + "&q=" + encodeURIComponent(F.q)).then(function (d) {
          var c = d.counts, total = Object.keys(c).reduce(function (a, k) { return a + c[k]; }, 0);
          document.getElementById("hk").innerHTML = K.kpi("Applications", K.num(total), F.job ? F.job : "all positions") +
            K.kpi("New", K.num(c.new), "not looked at yet", c.new ? "warn" : "") + K.kpi("Shortlisted", K.num(c.shortlisted)) +
            K.kpi("Interview", K.num(c.interview)) + K.kpi("Selected", K.num(c.selected), "", "good") + K.kpi("Rejected", K.num(c.rejected));
          var h = "<thead><tr><th>Received</th><th>Candidate</th><th>Position</th><th class=\"num\">Exp.</th><th>Salary now → expected</th><th class=\"num\">Notice</th><th>English</th><th>Rating</th><th>Status</th></tr></thead><tbody>";
          if (!d.items.length) h += '<tr><td colspan="9" class="empty">No applications match.</td></tr>';
          d.items.forEach(function (a) {
            h += '<tr class="click" data-app="' + a.id + '"><td>' + K.when(a.submitted_at) + '<br><span class="muted2">' + K.esc(a.ref) + "</span></td><td><b>" + K.esc(a.name) +
              '</b><br><span class="muted2">' + K.esc(a.city) + " · " + K.esc(a.qualification) + "</span></td><td>" + K.esc(a.job_code) +
              '</td><td class="num">' + (a.total_exp == null ? "—" : a.total_exp + " y") + "</td><td>" + lpa(a.current_ctc) + " → " + lpa(a.expected_ctc) +
              '</td><td class="num">' + (a.notice_days == null ? "—" : a.notice_days + " d") + "</td><td>" + pill(a.grammar_score + "/" + a.grammar_total, engCls(a.grammar_score, a.grammar_total)) +
              "</td><td>" + stars(a.rating) + "</td><td>" + pill(STATUS[a.status] || a.status, STATUS_CLS[a.status]) + "</td></tr>";
          });
          document.getElementById("ht").innerHTML = h + "</tbody>";
        }).catch(K.fail);
      }
      document.getElementById("hj").onchange = function () { F.job = this.value; load(); };
      document.getElementById("hs").onchange = function () { F.status = this.value; load(); };
      document.getElementById("ho").onchange = function () { F.sort = this.value; load(); };
      var t = null;
      document.getElementById("hq").oninput = function () { var v = this.value; clearTimeout(t); t = setTimeout(function () { F.q = v; load(); }, 300); };
      document.getElementById("hcsv").onclick = function () { location.href = K.api + "/hr/applications.csv?job=" + encodeURIComponent(F.job); };
      document.getElementById("ht").onclick = function (e) { var tr = e.target.closest("tr[data-app]"); if (tr) openApp(tr.getAttribute("data-app"), load); };
      load();
      if (sub) openApp(sub, load);
    }).catch(K.fail);
  }

  function answerText(q, a) {
    if (a == null || a === "") return '<span class="muted2">—</span>';
    if (q.type === "yesno") return (a.v === "yes" ? "<b>Yes</b>" : "No") + (a.detail ? " · " + K.esc(a.detail) : "");
    if (q.type === "multi") return K.esc((a || []).join(", "));
    if (q.type === "url") return '<a href="' + K.esc(a) + '" target="_blank" rel="noopener noreferrer">' + K.esc(a) + "</a>";
    return K.esc(a);
  }

  function openApp(id, after) {
    var dr = drawerBox(), box = dr.querySelector(".cdrawer-in");
    dr.hidden = false; box.classList.add("wide");
    box.innerHTML = '<p class="empty">Loading…</p>';
    if (location.hash !== "#hiring/" + id) history.replaceState(null, "", "#hiring/" + id);
    function close() { dr.hidden = true; box.classList.remove("wide"); box.innerHTML = ""; history.replaceState(null, "", "#hiring"); if (after) after(); }
    K.get("/hr/applications/" + id).then(function (a) {
      var base = K.api + "/hr/applications/" + a.id + "/file/";
      var canEdit = has("hiring.manage"), canDel = has("hiring.delete");
      var qs = (a.form ? a.form.common.concat(a.form.questions) : []);
      var h = '<div class="cdrawer-top"><div><b style="font-size:18px">' + K.esc(a.name) + '</b><br><span class="muted2">' + K.esc(a.ref) + " · " + K.esc(a.job_code) + " " + K.esc(a.job_title) +
        " · " + K.when(a.submitted_at) + '</span></div><button class="abtn g" type="button" data-close>Close</button></div>';
      h += '<div class="app-actions">' +
        (canEdit ? '<select id="as">' + Object.keys(STATUS).map(function (s) { return '<option value="' + s + '"' + (a.status === s ? " selected" : "") + ">" + STATUS[s] + "</option>"; }).join("") + "</select>"
          : pill(STATUS[a.status], STATUS_CLS[a.status])) +
        stars(a.rating, canEdit ? "r" : "") +
        '<a class="abtn" href="' + base + 'cv">Download CV</a><a class="abtn g" href="' + base + 'video?download=1">Download video</a>' +
        (canDel ? '<button class="abtn r" type="button" id="adel">Remove</button>' : "") + '</div><p class="msg" id="am"></p>';
      h += '<video class="app-video" controls preload="metadata" playsinline src="' + base + 'video"></video>';
      h += '<div class="app-grid"><div class="card"><h3>Contact</h3><dl>' +
        "<dt>Phone</dt><dd><a href=\"tel:" + K.esc(a.phone) + '">' + K.esc(a.phone) + "</a></dd><dt>Email</dt><dd><a href=\"mailto:" + K.esc(a.email) + '">' + K.esc(a.email) + "</a></dd>" +
        "<dt>City</dt><dd>" + K.esc(a.city) + "</dd>" + (a.current_company ? "<dt>Company</dt><dd>" + K.esc(a.current_company) + "</dd>" : "") +
        (a.linkedin ? '<dt>LinkedIn</dt><dd><a href="' + K.esc(a.linkedin) + '" target="_blank" rel="noopener noreferrer">Open profile</a></dd>' : "") + "</dl></div>" +
        '<div class="card"><h3>Education &amp; experience</h3><dl><dt>Qualification</dt><dd>' + K.esc(a.qualification) + (a.degree ? " · " + K.esc(a.degree) : "") + "</dd>" +
        (a.institute ? "<dt>College</dt><dd>" + K.esc(a.institute) + (a.passing_year ? " (" + a.passing_year + ")" : "") + "</dd>" : "") +
        "<dt>Grade</dt><dd>" + K.esc(a.grade) + "</dd><dt>Experience</dt><dd>" + a.total_exp + " years total · " + a.relevant_exp + " in this kind of role</dd>" +
        "<dt>Salary</dt><dd>" + lpa(a.current_ctc) + " now → " + lpa(a.expected_ctc) + " expected (per year)</dd><dt>Notice</dt><dd>" + a.notice_days + " days</dd></dl></div></div>";
      h += '<div class="card"><h3>Screening answers</h3><dl class="qa">' + qs.map(function (q) { return "<dt>" + K.esc(q.q) + "</dt><dd>" + answerText(q, a.answers[q.id]) + "</dd>"; }).join("") + "</dl></div>";
      h += '<div class="card"><h3>English test ' + pill(a.grammar_score + " / " + a.grammar_total, engCls(a.grammar_score, a.grammar_total)) +
        (a.grammar_seconds ? ' <span class="muted2">in ' + Math.floor(a.grammar_seconds / 60) + " min " + (a.grammar_seconds % 60) + " s</span>" : "") + '</h3><ol class="eng">' +
        a.grammar_detail.map(function (g) {
          return '<li class="' + (g.ok ? "ok" : "no") + '"><span>' + K.esc(g.q) + "</span><b>" + (g.ok ? "✓ " : "✗ ") + K.esc(g.chosen || "no answer") + "</b>" +
            (g.ok ? "" : '<em>Correct: ' + K.esc(g.correct) + "</em>") + "</li>";
        }).join("") + "</ol></div>";
      h += '<div class="card"><h3>Rapid round</h3><dl class="qa">' + (a.form ? a.form.rapid : []).map(function (r) { return "<dt>" + K.esc(r.q) + "</dt><dd>" + K.esc(a.rapid[r.id] || "—") + "</dd>"; }).join("") + "</dl></div>";
      h += '<div class="card"><h3>Assignment</h3><p class="muted2">' + K.esc(a.form ? a.form.assignment : "") + '</p><div class="assign">' + K.esc(a.assignment) + "</div></div>";
      h += '<div class="card"><h3>HR notes</h3>' + (canEdit ? '<textarea id="an" rows="4" placeholder="Interview feedback, next step, salary discussion…">' + K.esc(a.notes || "") + '</textarea><div class="bar" style="margin-top:8px"><button class="abtn" type="button" id="ansave">Save notes</button></div>'
        : '<p>' + K.esc(a.notes || "—") + "</p>") + (a.updated_by ? '<p class="muted2">Last change by ' + K.esc(a.updated_by) + " · " + K.when(a.updated_at) + "</p>" : "") + "</div>";
      box.innerHTML = h;
      fixDuration(box.querySelector(".app-video"));
      var msg = document.getElementById("am");
      function patch(body, text) {
        return K.call("PATCH", "/hr/applications/" + a.id, body).then(function (d) {
          K.say(msg, true, text + (d.job_filled ? " The position is now full and has been taken off the careers page." : ""));
        }).catch(function (er) { K.say(msg, false, er.message); });
      }
      var st = document.getElementById("as");
      if (st) st.onchange = function () { patch({ status: st.value }, "Status: " + STATUS[st.value] + "."); };
      var sv = document.getElementById("ansave");
      if (sv) sv.onclick = function () { patch({ notes: document.getElementById("an").value }, "Notes saved."); };
      var del = document.getElementById("adel");
      if (del) del.onclick = function () {
        if (!confirm("Remove the application of " + a.name + " with the CV and video? This cannot be undone.")) return;
        K.call("DELETE", "/hr/applications/" + a.id).then(close).catch(function (er) { K.say(msg, false, er.message); });
      };
      var sr = box.querySelector('[data-stars="r"]');
      if (sr) {
        var rate = function (e) {
          var s = e.target.getAttribute("data-star"); if (!s) return;
          if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
          sr.querySelectorAll("i").forEach(function (i) { i.className = Number(i.getAttribute("data-star")) <= Number(s) ? "on" : ""; });
          patch({ rating: Number(s) }, "Rating saved.");
        };
        sr.onclick = rate; sr.onkeydown = rate;
      }
    }).catch(function (e) { box.innerHTML = '<p class="empty">' + K.esc(e.message) + '</p><button class="abtn g" data-close type="button">Close</button>'; });
    dr.onclick = function (e) { if (e.target === dr || e.target.hasAttribute("data-close")) close(); };
  }

  // ================================================================ job posts
  function jobs() {
    var m = K.main;
    K.loading();
    K.get("/hr/jobs").then(function (d) {
      var origin = location.origin;
      var h = K.head("Job posts", "What candidates see on the careers page. A post leaves the site when it is paused, closed or filled (automatically when the selected candidates reach the openings).") +
        (has("jobs.manage") ? '<div class="bar"><button class="abtn" type="button" id="jnew">+ New job post</button><a class="abtn g" href="/careers/" target="_blank" rel="noopener">See careers page</a></div>' : "") +
        '<div id="jform"></div><div class="tblw"><table class="tbl"><thead><tr><th>Code</th><th>Position</th><th>Status</th><th class="num">Openings</th><th class="num">Applications</th><th>Link for LinkedIn</th><th></th></tr></thead><tbody>';
      if (!d.jobs.length) h += '<tr><td colspan="7" class="empty">No job posts yet.</td></tr>';
      d.jobs.forEach(function (j) {
        var link = origin + "/careers/apply/?job=" + encodeURIComponent(j.code);
        h += "<tr><td><b>" + K.esc(j.code) + "</b></td><td>" + K.esc(j.title) + '<br><span class="muted2">' + K.esc(j.department || "") + " · " + K.esc(j.location || "") + "</span></td><td>" +
          pill(j.status, JOB_CLS[j.status]) + (j.on_site ? '<br><span class="muted2">on the site</span>' : '<br><span class="muted2">hidden</span>') + '</td><td class="num">' + j.openings +
          (j.selected ? '<br><span class="muted2">' + j.selected + " selected</span>" : "") + '</td><td class="num"><a href="#hiring" data-jobapps="' + K.esc(j.code) + '">' + j.total + "</a>" +
          (j.new ? '<br><span class="pill warn">' + j.new + " new</span>" : "") + '</td><td><button class="abtn g sm" type="button" data-copy="' + K.esc(link) + '">Copy link</button></td><td class="acts">' +
          (has("jobs.manage") ? '<button class="abtn g sm" type="button" data-edit="' + j.id + '">Edit</button> ' +
            (j.status === "open" ? '<button class="abtn g sm" type="button" data-st="paused" data-id="' + j.id + '">Pause</button> <button class="abtn g sm" type="button" data-st="filled" data-id="' + j.id + '">Mark filled</button> <button class="abtn r sm" type="button" data-st="closed" data-id="' + j.id + '">Close</button>'
              : '<button class="abtn sm" type="button" data-st="open" data-id="' + j.id + '">Open again</button>') : "") + "</td></tr>";
      });
      m.innerHTML = h + '</tbody></table></div><p class="msg" id="jm"></p>';
      var jm = document.getElementById("jm");
      m.onclick = function (e) {
        var t = e.target;
        if (t.id === "jnew") { jobForm(null, d); return; }
        if (t.hasAttribute("data-edit")) { jobForm(d.jobs.filter(function (x) { return String(x.id) === t.getAttribute("data-edit"); })[0], d); return; }
        if (t.hasAttribute("data-copy")) {
          var v = t.getAttribute("data-copy");
          (navigator.clipboard ? navigator.clipboard.writeText(v) : Promise.reject()).then(function () { K.say(jm, true, "Copied: " + v); }, function () { window.prompt("Copy this link:", v); });
          return;
        }
        if (t.hasAttribute("data-jobapps")) { F.job = t.getAttribute("data-jobapps"); F.status = ""; return; }
        var st = t.getAttribute("data-st");
        if (st) {
          if (st === "closed" && !confirm("Close this post? It will leave the careers page. Applications stay in Hiring.")) return;
          K.call("PATCH", "/hr/jobs/" + t.getAttribute("data-id"), { status: st }).then(jobs).catch(function (er) { K.say(jm, false, er.message); });
        }
      };
    }).catch(K.fail);
  }

  function jobForm(j, d) {
    var box = document.getElementById("jform"), x = j || { status: "open", openings: 1, location: "Greater Noida West, Uttar Pradesh", work_mode: "Office", job_type: "Full-time" };
    function inp(k, label, attrs, wide) { return "<label" + (wide ? ' class="wide"' : "") + ">" + label + '<input name="' + k + '" value="' + K.esc(x[k] == null ? "" : x[k]) + '" ' + (attrs || "") + "></label>"; }
    function sel(k, label, opts) { return "<label>" + label + '<select name="' + k + '">' + opts.map(function (o) { return '<option value="' + K.esc(o[0]) + '"' + (String(x[k] || "") === o[0] ? " selected" : "") + ">" + K.esc(o[1]) + "</option>"; }).join("") + "</select></label>"; }
    var sets = [["", "Common questions only"]].concat(Object.keys(d.question_sets).map(function (k) { return [k, k + " · " + d.question_sets[k]]; }));
    box.innerHTML = '<div class="card jobcard"><h3>' + (j ? "Edit " + K.esc(j.code) : "New job post") + '</h3><form class="frm" id="jf">' +
      (j ? "" : inp("code", "Code (empty = next number)", 'maxlength="12" placeholder="AG104"')) +
      inp("title", "Job title", 'maxlength="120" required') + inp("department", "Department", 'maxlength="80"') + inp("location", "Location", 'maxlength="120"') +
      sel("work_mode", "Work mode", [["Office", "Office"], ["Remote", "Remote"], ["Hybrid", "Hybrid"]]) +
      sel("job_type", "Type", [["Full-time", "Full-time"], ["Part-time", "Part-time"], ["Internship", "Internship"], ["Contract", "Contract"]]) +
      inp("experience", "Experience", 'maxlength="60" placeholder="1–3 years"') + inp("openings", "Openings", 'type="number" min="1" max="500"') +
      inp("salary_note", "Salary shown on site (optional)", 'maxlength="120" placeholder="₹3–4.5 lakh per year"') + inp("closes_on", "Last date (optional)", 'type="date"') +
      sel("question_set", "Question set", sets) +
      '<label class="wide">Short summary<textarea name="summary" rows="2" maxlength="600">' + K.esc(x.summary || "") + "</textarea></label>" +
      '<label class="wide">What they will do (one point per line)<textarea name="responsibilities" rows="5" maxlength="4000">' + K.esc(x.responsibilities || "") + "</textarea></label>" +
      '<label class="wide">What we look for (one point per line)<textarea name="requirements" rows="5" maxlength="4000">' + K.esc(x.requirements || "") + "</textarea></label>" +
      '<div class="wide bar"><button class="abtn" type="submit">' + (j ? "Save changes" : "Publish on the careers page") + '</button><button class="abtn g" type="button" id="jcancel">Cancel</button></div></form><p class="msg" id="jfm"></p></div>';
    box.scrollIntoView({ behavior: "smooth", block: "start" });
    document.getElementById("jcancel").onclick = function () { box.innerHTML = ""; };
    document.getElementById("jf").onsubmit = function (e) {
      e.preventDefault();
      var o = {};
      Array.prototype.forEach.call(this.elements, function (f) { if (f.name) o[f.name] = f.type === "number" ? (f.value === "" ? null : Number(f.value)) : f.value.trim(); });
      if (j && !o.question_set) o.question_set = "NONE";
      K.call(j ? "PATCH" : "POST", j ? "/hr/jobs/" + j.id : "/hr/jobs", o).then(jobs).catch(function (er) { K.say(document.getElementById("jfm"), false, er.message); });
    };
  }

  // ================================================================ rights
  function rights() {
    var m = K.main;
    K.loading();
    K.get("/hr/rights").then(function (d) {
      var keys = Object.keys(d.catalog);
      var h = K.head("Rights", "Give each employee only what they need. Admins have every right. An employee sees only the sections they have a right for.") +
        '<div class="tblw"><table class="tbl rights"><thead><tr><th>Employee</th>' + keys.map(function (k) { return '<th title="' + K.esc(d.catalog[k]) + '">' + K.esc(k) + "</th>"; }).join("") + "</tr></thead><tbody>";
      d.employees.forEach(function (e) {
        var admin = e.role === "admin";
        h += "<tr><td><b>" + K.esc(e.name || e.username) + '</b><br><span class="muted2">' + K.esc(e.username) + " · " + K.esc(e.role) + (e.active ? "" : " · inactive") + "</span></td>" +
          keys.map(function (k) {
            return '<td><input type="checkbox" aria-label="' + K.esc(k + " for " + e.username) + '" data-emp="' + e.id + '" value="' + K.esc(k) + '"' + (e.perms.indexOf(k) >= 0 ? " checked" : "") + (admin ? " disabled" : "") + "></td>";
          }).join("") + "</tr>";
      });
      h += '</tbody></table></div><p class="msg" id="rm"></p><div class="card"><h3>What each right allows</h3><dl class="qa">' +
        keys.map(function (k) { return "<dt>" + K.esc(k) + "</dt><dd>" + K.esc(d.catalog[k]) + "</dd>"; }).join("") + "</dl></div>";
      m.innerHTML = h;
      m.onchange = function (e) {
        var id = e.target.getAttribute("data-emp"); if (!id) return;
        var perms = Array.prototype.filter.call(m.querySelectorAll('input[data-emp="' + id + '"]'), function (c) { return c.checked; }).map(function (c) { return c.value; });
        K.call("PUT", "/hr/rights/" + id, { perms: perms }).then(function () { K.say(document.getElementById("rm"), true, "Saved. They see the change the next time they open the portal."); })
          .catch(function (er) { K.say(document.getElementById("rm"), false, er.message); e.target.checked = !e.target.checked; });
      };
    }).catch(K.fail);
  }

  window.ATE_HIRING = function (kit, view, sub) {
    K = kit;
    if (view === "jobs") jobs();
    else if (view === "rights") rights();
    else applications(sub);
  };
})();
