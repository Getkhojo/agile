/* Agile Tech Expert - staff/admin portal (vanilla JS, talks to /api/admin/*) */
(function () {
  "use strict";
  var API = (window.ATE && window.ATE.apiBase) || "/api";
  var ROOT = window.ATE_ROOT || "/";
  var LOGIN = ROOT + "portal/employee/";
  var app = document.getElementById("adm");
  if (!app) return;
  document.body.classList.add("portal-app");
  var main = app.querySelector(".adm-main"), nav = app.querySelector(".adm-nav");
  var ME = null, CLIENTS = [];

  var TABS = [
    { id: "overview", label: "Overview" },
    { id: "leads", label: "Leads", perm: "leads.view" },
    { id: "conversations", label: "AI conversations", perm: "conversations.view" },
    { id: "usage", label: "AI usage & cost", perm: "usage.view" },
    { id: "billing", label: "Billing & inventory", perm: "billing.access" },
    { id: "licenses", label: "Product licenses", perm: "licenses.access" },
    { id: "docs", label: "Quotations & letters", perm: "docs.access" },
    { id: "hiring", label: "Hiring", perm: "hiring.view" },
    { id: "jobs", label: "Job posts", perm: "jobs.manage" },
    { id: "users", label: "Users & rights", perm: "users.manage" },
    { id: "activity", label: "Activity log", perm: "activity.view" }
  ];
  function has(p) { return (ME.perms || []).indexOf(p) >= 0; }
  function allowed(t) { return !t.perm || has(t.perm); }

  // ---------- helpers
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function inr(n) { return "₹" + Number(n || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function num(n) { return Number(n || 0).toLocaleString("en-IN"); }
  function when(s) {
    if (!s) return "";
    var d = new Date(s); if (isNaN(d)) return esc(s);
    return d.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
  }
  function day(s) { var d = new Date(s); return isNaN(d) ? esc(s) : d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }); }
  function call(method, path, body) {
    return fetch(API + path, {
      method: method, credentials: "include",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      if (r.status === 401) { location.replace(LOGIN); throw new Error("signed out"); }
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) throw new Error(d.detail || ("Server error " + r.status));
        return d;
      });
    });
  }
  function get(p) { return call("GET", p); }
  function say(el, ok, text) { if (!el) return; el.className = "msg " + (ok ? "ok" : "err"); el.textContent = text; }
  function formData(form) {
    var o = {};
    Array.prototype.forEach.call(form.elements, function (f) { if (f.name) o[f.name] = f.type === "number" ? (f.value === "" ? null : Number(f.value)) : f.value.trim(); });
    return o;
  }
  function head(title, sub) { return "<h2>" + esc(title) + "</h2>" + (sub ? '<p class="adm-sub">' + sub + "</p>" : ""); }
  function kpi(label, value, extra, cls) { return '<div class="kpi ' + (cls || "") + '"><small>' + esc(label) + "</small><b>" + value + "</b>" + (extra ? "<em>" + extra + "</em>" : "") + "</div>"; }
  function loading() { main.innerHTML = '<p class="empty">Loading…</p>'; }
  function fail(e) { main.innerHTML = '<p class="empty">Could not load: ' + esc(e.message) + "</p>"; }

  // ---------- shell
  function buildNav() {
    var h = '<div class="adm-me"><b>' + esc(ME.name || ME.username) + "</b><small>" + esc(ME.role_name || "") + "</small></div>";
    TABS.forEach(function (t) {
      if (!allowed(t)) return;
      h += '<button type="button" data-tab="' + t.id + '">' + esc(t.label) + (t.id === "conversations" ? '<span class="badge" id="offBadge" hidden></span>' : "") + "</button>";
    });
    h += '<span class="sp"></span><button type="button" id="admBell" aria-haspopup="true" aria-expanded="false">Notifications<span class="badge" id="bellBadge" hidden></span></button>' +
      '<div class="bellbox" id="bellBox" hidden></div><button type="button" id="admOut">Log out</button>';
    nav.innerHTML = h;
    nav.addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b) return;
      if (b.id === "admOut") { call("POST", "/auth/logout").then(go, go); return; }
      if (b.id === "admBell") { toggleBell(); return; }
      location.hash = b.getAttribute("data-tab");
    });
    function go() { location.replace(LOGIN); }
  }
  // ---------- notifications (new job posts for everyone; new applications for those with the hiring right)
  var bellItems = [];
  function loadBell() {
    get("/hr/notifications").then(function (d) {
      bellItems = d.items;
      var b = document.getElementById("bellBadge");
      if (b) { b.hidden = !d.unread; b.textContent = d.unread; }
    }).catch(function () { /* the portal works without it */ });
  }
  function toggleBell() {
    var box = document.getElementById("bellBox"), btn = document.getElementById("admBell");
    if (!box.hidden) { box.hidden = true; btn.setAttribute("aria-expanded", "false"); return; }
    box.innerHTML = '<div class="bell-head"><b>Notifications</b><button type="button" class="abtn g sm" data-bellclose>Close</button></div>' +
      (bellItems.length ? bellItems.map(function (n) {
        var href = n.link || "";
        return '<a class="bell-item' + (n.seen ? "" : " unread") + '" href="' + esc(href.charAt(0) === "#" ? href : href ? ROOT + href.replace(/^\//, "") : "#") + '"' +
          (href && href.charAt(0) !== "#" ? ' target="_blank" rel="noopener"' : "") + "><b>" + esc(n.title) + "</b>" + (n.body ? "<span>" + esc(n.body) + "</span>" : "") + "<small>" + when(n.at) + "</small></a>";
      }).join("") : '<p class="empty">Nothing yet.</p>');
    box.hidden = false; btn.setAttribute("aria-expanded", "true");
    box.onclick = function (e) { if (e.target.hasAttribute("data-bellclose") || e.target.closest("a")) { box.hidden = true; btn.setAttribute("aria-expanded", "false"); } };
    call("POST", "/hr/notifications/read").then(function () { var b = document.getElementById("bellBadge"); if (b) b.hidden = true; });
  }

  function route() {
    var full = (location.hash || "#overview").slice(1), parts = full.split("/"), id = parts[0], sub = parts[1] || "";
    var ok = TABS.filter(allowed);
    var t = ok.filter(function (x) { return x.id === id; })[0] || ok[0];
    nav.querySelectorAll("button[data-tab]").forEach(function (b) { b.setAttribute("aria-current", b.getAttribute("data-tab") === t.id ? "page" : "false"); });
    main.onclick = main.onchange = main.onkeydown = null;
    VIEWS[t.id](t.id === id ? sub : "");
    main.focus({ preventScroll: true });
  }

  // ---------- views
  var VIEWS = {};

  VIEWS.overview = function () {
    loading();
    get("/admin/overview").then(function (d) {
      var badge = document.getElementById("offBadge");
      if (badge) { badge.hidden = !d.offtopic_unreviewed; badge.textContent = d.offtopic_unreviewed; }
      var h = head("Overview", "Welcome, " + esc(ME.name || ME.username) + ". Today at a glance.") + '<div class="kpis">';
      if (d.leads_total != null) h += kpi("New leads", num(d.leads_new), num(d.leads_today) + " today · " + num(d.leads_total) + " total", d.leads_new ? "warn" : "");
      if (d.conversations_today != null) h +=
        kpi("AI conversations today", num(d.conversations_today)) +
        kpi("Possibly off-topic", num(d.offtopic_unreviewed), "not reviewed yet", d.offtopic_unreviewed ? "warn" : "") +
        kpi("Answers marked bad", num(d.bad_answers), "", d.bad_answers ? "warn" : "") +
        kpi("Caller rating this month", d.caller_rating_avg != null ? d.caller_rating_avg + " / 10" : "—", num(d.caller_ratings) + " ratings from voice calls", d.caller_rating_avg != null && d.caller_rating_avg < 7 ? "warn" : "good");
      if (d.ai_month) {
        var m = d.ai_month, t = d.ai_today;
        h += kpi("Voice minutes this month", num(m.voice_minutes), num(m.voice_calls) + " calls · today " + num(t.voice_minutes) + " min") +
          kpi("Chat requests this month", num(m.chat_requests), "today " + num(t.chat_requests)) +
          kpi("AI cost this month (est.)", inr(m.estimated_inr), d.ai_billing === "free" ? "billed now " + inr(m.billed_inr) + " · free tier" : "billed " + inr(m.billed_inr)) +
          kpi("Active clients", num(d.clients), num(d.employees) + " staff accounts") +
          kpi("Outstanding (billing)", inr(d.invoices_unpaid_inr), num(d.invoices_unpaid) + " invoices not fully paid", d.invoices_unpaid ? "warn" : "") +
          kpi("Collected this month", inr(d.paid_this_month_inr), "", "good");
      }
      h += "</div>";
      var mine = TABS.filter(function (t) { return t.id !== "overview" && allowed(t); });
      h += '<div class="card"><h3>Your sections</h3><div class="qlinks">' + mine.map(function (t) {
        return '<a class="qlink" href="#' + t.id + '">' + esc(t.label) + "</a>";
      }).join("") + (mine.length ? "" : '<p class="muted2">No sections yet. Ask the admin to give you a role.</p>') + "</div></div>";
      main.innerHTML = h;
    }).catch(fail);
  };

  // selection helper for tables with checkboxes: returns {ids(), clear()}
  function picker(table, onChange) {
    table.addEventListener("change", function (e) {
      if (e.target.hasAttribute("data-all")) table.querySelectorAll("input[data-pick]").forEach(function (c) { c.checked = e.target.checked; });
      if (e.target.hasAttribute("data-all") || e.target.hasAttribute("data-pick")) onChange();
    });
    table.addEventListener("click", function (e) { if (e.target.matches("input[data-pick],input[data-all],td.pickc,th.pickc")) e.stopPropagation(); }, true);
    return {
      ids: function () { return Array.prototype.map.call(table.querySelectorAll("input[data-pick]:checked"), function (c) { return Number(c.getAttribute("data-pick")); }); }
    };
  }
  function confirmDel(what) { return confirm("Delete " + what + "? This cannot be undone."); }

  VIEWS.leads = function () {
    loading();
    get("/leads").then(function (d) {
      var rows = d.leads || [];
      var statuses = ["new", "contacted", "qualified", "won", "lost"];
      var canEdit = has("leads.edit"), canDel = has("leads.delete");
      main.innerHTML = head("Leads", "Inquiries from the website form, chat and voice. Change the status as you follow up.") +
        '<div class="bar"><input type="search" id="lq" placeholder="Search name, phone, service, message">' +
        '<select id="ls"><option value="">All statuses</option>' + statuses.map(function (s) { return '<option>' + s + "</option>"; }).join("") + "</select>" +
        '<button class="abtn g" id="lcsv" type="button">Download CSV</button>' +
        (canDel ? '<button class="abtn r" id="ldel" type="button" disabled>Delete selected</button>' : "") +
        '<span class="muted2 push" id="lcount"></span></div>' +
        '<div class="tblw"><table class="tbl leads" id="lt"></table></div><p class="msg" id="lmsg"></p>';
      var lt = document.getElementById("lt"), lm = document.getElementById("lmsg"), ldel = document.getElementById("ldel");
      var pick = picker(lt, function () { if (ldel) { var n = pick.ids().length; ldel.disabled = !n; ldel.textContent = n ? "Delete selected (" + n + ")" : "Delete selected"; } });
      function draw() {
        var q = document.getElementById("lq").value.toLowerCase(), s = document.getElementById("ls").value;
        var list = rows.filter(function (x) {
          return (!s || x.status === s) && (!q || [x.name, x.phone, x.service, x.message, x.company, x.email].join(" ").toLowerCase().indexOf(q) >= 0);
        });
        document.getElementById("lcount").textContent = list.length + " of " + rows.length;
        var h = "<thead><tr>" + (canDel ? '<th class="pickc"><input type="checkbox" data-all aria-label="Select all"></th>' : "") +
          "<th>When</th><th>Name</th><th>Phone</th><th>Service</th><th>Source</th><th>Message</th><th>Status</th><th>Notes</th>" + (canDel ? "<th></th>" : "") + "</tr></thead><tbody>";
        if (!list.length) h += '<tr><td colspan="10" class="empty">No leads.</td></tr>';
        list.forEach(function (x) {
          h += "<tr>" + (canDel ? '<td class="pickc"><input type="checkbox" data-pick="' + x.id + '" aria-label="Select"></td>' : "") +
            '<td class="nowrap">' + when(x.created_at) + "</td><td>" + esc(x.name) + (x.company ? '<br><span class="muted2">' + esc(x.company) + "</span>" : "") +
            '</td><td class="nowrap"><a href="tel:' + esc(x.phone) + '">' + esc(x.phone) + "</a></td><td>" + esc(x.service) + (x.mode ? '<br><span class="muted2">' + esc(x.mode) + "</span>" : "") +
            "</td><td>" + esc(x.source) + '</td><td class="msgc">' + esc(x.message) + "</td><td>" +
            (canEdit ? '<select data-lead="' + x.id + '">' + statuses.map(function (s2) { return "<option" + (s2 === x.status ? " selected" : "") + ">" + s2 + "</option>"; }).join("") + "</select>"
              : '<span class="pill">' + esc(x.status) + "</span>") + "</td><td>" +
            (canEdit ? '<input data-note="' + x.id + '" value="' + esc(x.notes || "") + '" placeholder="add note">' : esc(x.notes || "")) + "</td>" +
            (canDel ? '<td><button class="abtn r sm" type="button" data-ldel="' + x.id + '" title="Delete this lead">Delete</button></td>' : "") + "</tr>";
        });
        lt.innerHTML = h + "</tbody>";
        if (ldel) { ldel.disabled = true; ldel.textContent = "Delete selected"; }
      }
      function remove(ids) {
        var req = ids.length === 1 ? call("DELETE", "/admin/leads/" + ids[0]) : call("POST", "/admin/leads/delete", { ids: ids });
        req.then(function () {
          rows = rows.filter(function (r) { return ids.indexOf(r.id) < 0; });
          draw(); say(lm, true, ids.length + (ids.length === 1 ? " lead deleted." : " leads deleted."));
        }).catch(function (er) { say(lm, false, er.message); });
      }
      draw();
      document.getElementById("lq").addEventListener("input", draw);
      document.getElementById("ls").addEventListener("change", draw);
      if (ldel) ldel.addEventListener("click", function () { var ids = pick.ids(); if (ids.length && confirmDel(ids.length + " lead(s)")) remove(ids); });
      lt.addEventListener("click", function (e) {
        var id = e.target.getAttribute("data-ldel"); if (!id) return;
        if (confirmDel("this lead")) remove([Number(id)]);
      });
      lt.addEventListener("change", function (e) {
        var id = e.target.getAttribute("data-lead") || e.target.getAttribute("data-note"); if (!id) return;
        var body = e.target.hasAttribute("data-lead") ? { status: e.target.value } : { notes: e.target.value };
        call("PATCH", "/admin/leads/" + id, body).then(function () {
          rows.forEach(function (r) { if (String(r.id) === id) { if (body.status) r.status = body.status; if (body.notes != null) r.notes = body.notes; } });
          say(lm, true, "Saved.");
        }).catch(function (er) { say(lm, false, er.message); });
      });
      document.getElementById("lcsv").addEventListener("click", function () {
        fetch(API + "/leads.csv", { credentials: "include" }).then(function (r) { return r.text(); }).then(function (t) {
          var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([t], { type: "text/csv" })); a.download = "agile-leads.csv";
          document.body.appendChild(a); a.click(); a.remove();
        });
      });
    }).catch(fail);
  };

  VIEWS.conversations = function () {
    var canDel = has("conversations.delete");
    main.innerHTML = head("AI conversations", "Every website chat and voice call, word for word. Check that visitors ask relevant things and that the AI answers well.") +
      '<div class="bar"><select id="ck"><option value="">Chat + voice</option><option value="voice">Voice calls</option><option value="chat">Chat</option></select>' +
      '<select id="cf"><option value="">All</option><option value="offtopic">Possibly off-topic</option><option value="unreviewed">Not reviewed</option><option value="bad">Marked bad</option><option value="good">Marked good</option></select>' +
      '<input type="search" id="cq" placeholder="Search words in the conversation"><button class="abtn g" id="cgo" type="button">Search</button>' +
      (canDel ? '<button class="abtn r" id="cdel" type="button" disabled>Delete selected</button>' : "") + "</div>" +
      '<div class="tblw"><table class="tbl" id="ct"></table></div><div class="bar pager"><button class="abtn g sm" id="cprev" type="button">Previous</button><button class="abtn g sm" id="cnext" type="button">Next</button><span class="muted2" id="cpage"></span></div><p class="msg" id="cmsg"></p>';
    var off = 0, LIM = 50, ct = document.getElementById("ct"), cdel = document.getElementById("cdel"), cm = document.getElementById("cmsg");
    var pick = picker(ct, function () { if (cdel) { var n = pick.ids().length; cdel.disabled = !n; cdel.textContent = n ? "Delete selected (" + n + ")" : "Delete selected"; } });
    function load() {
      var q = "?limit=" + LIM + "&offset=" + off + "&kind=" + document.getElementById("ck").value + "&flag=" + document.getElementById("cf").value + "&q=" + encodeURIComponent(document.getElementById("cq").value);
      ct.innerHTML = '<tr><td class="empty">Loading…</td></tr>';
      if (cdel) { cdel.disabled = true; cdel.textContent = "Delete selected"; }
      get("/admin/conversations" + q).then(function (d) {
        var h = "<thead><tr>" + (canDel ? '<th class="pickc"><input type="checkbox" data-all aria-label="Select all"></th>' : "") +
          "<th>When</th><th>Type</th><th>First question</th><th class=\"num\">Turns</th><th>Flags</th><th>Review</th>" + (canDel ? "<th></th>" : "") + "</tr></thead><tbody>";
        if (!d.items.length) h += '<tr><td colspan="8" class="empty">No conversations match.</td></tr>';
        d.items.forEach(function (c) {
          h += '<tr class="click' + (c.rating === "bad" ? " badrow" : "") + '" data-conv="' + c.id + '">' + (canDel ? '<td class="pickc"><input type="checkbox" data-pick="' + c.id + '" aria-label="Select"></td>' : "") +
            '<td class="nowrap">' + when(c.started_at) + "</td><td>" +
            (c.kind === "voice" ? '<span class="pill voice">Voice' + (c.seconds ? " · " + Math.round(c.seconds) + "s" : "") + "</span>" : '<span class="pill">Chat</span>') +
            "</td><td>" + esc((c.first_q || "(visitor did not speak)").slice(0, 110)) + '</td><td class="num">' + c.turns + "</td><td>" +
            (c.offtopic ? '<span class="pill warn">Off-topic?</span>' : "") + (c.caller_rating ? ' <span class="pill ' + (c.caller_rating >= 7 ? "good" : "bad") + '">' + c.caller_rating + "/10</span>" : "") + "</td><td>" +
            (c.rating === "good" ? '<span class="pill good">Good</span>' : c.rating === "bad" ? '<span class="pill bad">Bad</span>' : '<span class="pill off">—</span>') + "</td>" +
            (canDel ? '<td><button class="abtn r sm" type="button" data-cdel="' + c.id + '">Delete</button></td>' : "") + "</tr>";
        });
        ct.innerHTML = h + "</tbody>";
        document.getElementById("cpage").textContent = (d.total ? (off + 1) + "–" + Math.min(off + LIM, d.total) : 0) + " of " + d.total;
        document.getElementById("cprev").disabled = off === 0;
        document.getElementById("cnext").disabled = off + LIM >= d.total;
      }).catch(fail);
    }
    function remove(ids) {
      var req = ids.length === 1 ? call("DELETE", "/admin/conversations/" + ids[0]) : call("POST", "/admin/conversations/delete", { ids: ids });
      req.then(function () { say(cm, true, ids.length + (ids.length === 1 ? " conversation deleted." : " conversations deleted.")); load(); })
        .catch(function (er) { say(cm, false, er.message); });
    }
    ["ck", "cf"].forEach(function (id) { document.getElementById(id).addEventListener("change", function () { off = 0; load(); }); });
    document.getElementById("cgo").addEventListener("click", function () { off = 0; load(); });
    document.getElementById("cq").addEventListener("keydown", function (e) { if (e.key === "Enter") { off = 0; load(); } });
    document.getElementById("cprev").addEventListener("click", function () { off = Math.max(0, off - LIM); load(); });
    document.getElementById("cnext").addEventListener("click", function () { off += LIM; load(); });
    if (cdel) cdel.addEventListener("click", function () { var ids = pick.ids(); if (ids.length && confirmDel(ids.length + " conversation(s)")) remove(ids); });
    ct.addEventListener("click", function (e) {
      var did = e.target.getAttribute("data-cdel");
      if (did) { e.stopPropagation(); if (confirmDel("this conversation")) remove([Number(did)]); return; }
      if (e.target.closest(".pickc")) return;
      var tr = e.target.closest("tr[data-conv]"); if (tr) openConv(tr.getAttribute("data-conv"), load);
    });
    load();
  };

  var drawer = document.getElementById("convDrawer");
  if (drawer) document.body.appendChild(drawer);   // escape transformed parents so it covers the whole screen
  function openConv(id, after) {
    drawer.hidden = false;
    var box = drawer.querySelector(".cdrawer-in");
    box.innerHTML = '<p class="empty">Loading…</p>';
    get("/admin/conversations/" + id).then(function (d) {
      var c = d.conversation, h = '<div class="cdrawer-top"><div><b>' + (c.kind === "voice" ? "Voice call" : "Chat") + " #" + c.id + '</b><br><span class="muted2">' +
        when(c.started_at) + (c.gender ? " · " + esc(c.gender) + " voice" : "") + (d.voice ? " · " + Math.round(d.voice.seconds || 0) + "s · ended: " + esc(d.voice.end_reason) + (d.voice.rating ? " · caller rating: " + d.voice.rating + "/10" + (d.voice.feedback ? " (" + esc(d.voice.feedback) + ")" : "") : "") : "") +
        (c.page ? " · " + esc(c.page) : "") + '</span></div><button class="abtn g" type="button" data-close>Close</button></div>';
      if (c.offtopic) h += '<div class="note">Flagged as possibly off-topic: none of the visitor\'s words matched Agile\'s services. Please check.</div>';
      h += '<div class="chatlog">';
      d.turns.forEach(function (t) {
        h += '<div class="bub ' + (t.role === "you" ? "you" : "agile") + '">' + esc(t.text) + "<small>" + (t.role === "you" ? "Visitor" : "Agile") +
          (t.provider ? " · " + esc(t.provider) : "") + (t.in_tok ? " · " + num(t.in_tok) + "/" + num(t.out_tok) + " tokens" : "") + "</small></div>";
      });
      h += "</div>";
      if (has("conversations.review")) h += '<div class="card"><h3>Was the AI\'s answer good?</h3><div class="bar">' +
        '<button class="abtn ' + (c.rating === "good" ? "" : "g") + '" data-rate="good" type="button">👍 Good</button>' +
        '<button class="abtn ' + (c.rating === "bad" ? "r" : "g") + '" data-rate="bad" type="button">👎 Bad</button>' +
        '<button class="abtn g" data-rate="" type="button">Clear</button></div>' +
        '<input id="rnote" style="width:100%;font:inherit;font-size:13px;padding:8px 10px;border:1px solid #cfe1df;border-radius:9px" placeholder="What should it have said? (optional)" value="' + esc(c.note || "") + '">' +
        '<p class="msg" id="rmsg">' + (c.reviewed_by ? "Last reviewed by " + esc(c.reviewed_by) + " · " + when(c.reviewed_at) : "") + "</p></div>";
      if (has("conversations.delete")) h += '<div class="bar"><button class="abtn r" type="button" data-cvdel>Delete this conversation</button></div>';
      box.innerHTML = h;
    }).catch(function (e) { box.innerHTML = '<p class="empty">' + esc(e.message) + '</p><button class="abtn g" data-close type="button">Close</button>'; });
    drawer.onclick = function (e) {
      if (e.target === drawer || e.target.hasAttribute("data-close")) { drawer.hidden = true; if (after) after(); return; }
      if (e.target.hasAttribute("data-cvdel")) {
        if (!confirm("Delete this conversation? This cannot be undone.")) return;
        call("DELETE", "/admin/conversations/" + id).then(function () { drawer.hidden = true; if (after) after(); })
          .catch(function (er) { alert(er.message); });
        return;
      }
      var r = e.target.getAttribute("data-rate"); if (r === null) return;
      call("POST", "/admin/conversations/" + id + "/review", { rating: r || null, note: document.getElementById("rnote").value })
        .then(function () { say(document.getElementById("rmsg"), true, "Saved."); drawer.querySelectorAll("[data-rate]").forEach(function (b) {
          var v = b.getAttribute("data-rate"); b.className = "abtn " + (v && v === r ? (v === "bad" ? "r" : "") : "g"); }); })
        .catch(function (er) { say(document.getElementById("rmsg"), false, er.message); });
    };
  }
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && drawer && !drawer.hidden) drawer.click(); });

  VIEWS.usage = function () {
    main.innerHTML = head("AI usage & cost", "Voice minutes, chat requests and what they cost. Estimates use the rates in the server settings; Google's billing page is the final word.") +
      '<div class="bar"><select id="ud"><option value="7">Last 7 days</option><option value="30" selected>Last 30 days</option><option value="90">Last 90 days</option></select></div><div id="ub"><p class="empty">Loading…</p></div>';
    function load() {
      get("/admin/usage?days=" + document.getElementById("ud").value).then(function (d) {
        var s = d.summary, r = d.rates, rows = d.days, max = Math.max.apply(null, rows.map(function (x) { return x.total_inr; }).concat([0.01]));
        var h = (r.billing === "free" ? '<div class="note">Gemini is on the <b>free tier</b>: nothing is billed right now (billed ' + inr(s.billed_inr) +
          '). The estimate shows what this usage would cost on the paid plan.</div>' : "") +
          '<div class="kpis">' + kpi("Voice calls", num(s.voice_calls)) + kpi("Voice minutes", num(s.voice_minutes), "≈ " + inr(r.voice_inr_per_min) + " per minute") +
          kpi("Chat requests", num(s.chat_requests)) + kpi("Estimated cost", inr(s.estimated_inr)) + kpi("Billed now", inr(s.billed_inr), "", "good") + "</div>" +
          '<div class="card"><h3>Estimated cost per day</h3><div class="bars">' + rows.map(function (x) {
            return '<i style="height:' + Math.max(1.5, x.total_inr / max * 100) + '%" data-t="' + esc(x.date) + ": " + inr(x.total_inr) + '"></i>';
          }).join("") + '</div></div><div class="tblw"><table class="tbl"><thead><tr><th>Date</th><th class="num">Voice calls</th><th class="num">Voice min</th><th class="num">Voice ₹</th>' +
          '<th class="num">Chat requests</th><th>Chat by AI</th><th class="num">Chat tokens in/out</th><th class="num">Chat ₹</th><th class="num">Total ₹</th></tr></thead><tbody>';
        rows.slice().reverse().forEach(function (x) {
          var by = Object.keys(x.chat_by_provider).map(function (k) { return esc(k) + " " + x.chat_by_provider[k]; }).join(", ");
          h += "<tr><td>" + day(x.date) + '</td><td class="num">' + x.voice_calls + '</td><td class="num">' + x.voice_minutes + '</td><td class="num">' + inr(x.voice_inr) +
            '</td><td class="num">' + x.chat_requests + "</td><td>" + (by || "—") + '</td><td class="num">' + num(x.chat_in_tokens) + " / " + num(x.chat_out_tokens) +
            '</td><td class="num">' + inr(x.chat_inr) + '</td><td class="num"><b>' + inr(x.total_inr) + "</b></td></tr>";
        });
        h += '</tbody></table></div><p class="muted2" style="margin-top:12px">Rates: 1 USD = ₹' + r.usd_inr + " · voice ₹" + r.voice_inr_per_min + "/min · chat per 1M tokens: " +
          Object.keys(r.price_usd_per_million).map(function (k) { var p = r.price_usd_per_million[k]; return esc(k) + " $" + p[0] + " in / $" + p[1] + " out"; }).join(" · ") +
          ". Change them in backend/.env (USD_INR, VOICE_INR_PER_MIN, PRICE_*, AI_BILLING).</p>";
        document.getElementById("ub").innerHTML = h;
      }).catch(fail);
    }
    document.getElementById("ud").addEventListener("change", load);
    load();
  };

  // ---------- Users & rights: team logins, roles with rights, client logins
  function rightsGrid(catalog, checked, locked, name) {
    var groups = {};
    catalog.forEach(function (c) { (groups[c.group] = groups[c.group] || []).push(c); });
    return '<div class="rgrid">' + Object.keys(groups).map(function (g) {
      return '<fieldset class="rgrp"><legend>' + esc(g) + "</legend>" + groups[g].map(function (c) {
        var lock = locked && locked.indexOf(c.key) >= 0, on = lock || checked.indexOf(c.key) >= 0;
        return '<label class="rchk' + (lock ? " lock" : "") + '"><input type="checkbox" name="' + name + '" value="' + c.key + '"' + (on ? " checked" : "") + (lock ? " disabled" : "") +
          "><span>" + esc(c.label) + (lock ? ' <em>from role</em>' : "") + "</span></label>";
      }).join("") + "</fieldset>";
    }).join("") + "</div>";
  }
  function modal(html) {
    var m = document.createElement("div");
    m.className = "cdrawer amodal"; m.innerHTML = '<div class="cdrawer-in">' + html + "</div>";
    document.body.appendChild(m);
    m.addEventListener("click", function (e) { if (e.target === m || e.target.hasAttribute("data-close")) m.remove(); });
    return m;
  }

  VIEWS.users = function (sub) {
    loading();
    get("/admin/users").then(function (d) {
      CLIENTS = d.clients;
      var isAdmin = d.me.is_admin, tab = ["team", "roles", "clients"].indexOf(sub) >= 0 ? sub : "team";
      var roleById = {}; d.roles.forEach(function (r) { roleById[r.id] = r; });
      function canGive(r) { return isAdmin || r.perms.every(function (p) { return d.me.perms.indexOf(p) >= 0; }); }
      function roleOptions(sel, admin) {
        return (isAdmin ? '<option value="0"' + (admin ? " selected" : "") + ">Admin (everything)</option>" : "") +
          d.roles.map(function (r) {
            return '<option value="' + r.id + '"' + (!admin && sel === r.id ? " selected" : "") + (canGive(r) ? "" : " disabled") + ">" + esc(r.name) + "</option>";
          }).join("") + (sel == null && !admin ? '<option value="" selected>Old access (pick a role)</option>' : "");
      }
      var h = head("Users & rights", "Logins for your team and clients. Each team member gets a role (a set of rights); you can tick extra rights for one person. People only see the sections they have rights for.") +
        '<div class="seg" role="tablist">' + [["team", "Team (" + d.employees.length + ")"], ["roles", "Roles & rights (" + d.roles.length + ")"], ["clients", "Clients (" + d.clients.length + ")"]].map(function (t) {
          return '<a role="tab" href="#users/' + t[0] + '" aria-selected="' + (tab === t[0]) + '">' + esc(t[1]) + "</a>";
        }).join("") + "</div>";

      if (tab === "team") {
        h += '<div class="card"><h3>Add a team member</h3><form class="frm" id="fe" autocomplete="off">' +
          '<label>Username<input name="username" required placeholder="e.g. riya"></label><label>Full name<input name="name" placeholder="Riya Sharma"></label>' +
          '<label>Password (min 8)<input name="password" type="password" required autocomplete="new-password"></label>' +
          '<label>Role<select name="role_id" required><option value="" disabled selected>Choose a role</option>' + roleOptions(-1, false) + "</select></label>" +
          '<button class="abtn" type="submit">Create login</button></form><p class="msg" id="fem"></p></div>';
        h += '<div class="tblw"><table class="tbl team"><thead><tr><th>Team member</th><th>Role</th><th>Rights</th><th>Status</th><th>Password</th><th class="acts">Actions</th></tr></thead><tbody>';
        d.employees.forEach(function (u) {
          var self = u.id === d.me.id, adm = u.role === "admin";
          var locked = (self && !isAdmin) || (!isAdmin && adm);
          h += '<tr data-uid="' + u.id + '"><td><b>' + esc(u.name || u.username) + "</b>" + (self ? ' <span class="pill">you</span>' : "") + '<br><span class="muted2">' + esc(u.username) + "</span></td>" +
            "<td>" + (locked || (self && adm) ? '<span class="pill ' + (adm ? "voice" : "") + '">' + esc(u.role_name) + "</span>"
              : '<select data-e-role="' + u.id + '">' + roleOptions(u.role_id, adm) + "</select>") + "</td>" +
            '<td><button class="abtn g sm" type="button" data-e-rights="' + u.id + '"' + (locked || adm ? " disabled" : "") + ">" + (adm ? "All rights" : u.rights.length + " rights" + (u.extra.length ? " (+" + u.extra.length + " extra)" : "")) + "</button></td>" +
            "<td>" + (u.active ? '<span class="pill good">Active</span>' : '<span class="pill off">Disabled</span>') + "</td>" +
            '<td><div class="pwbox"><input type="password" data-e-pw="' + u.id + '" placeholder="New password" autocomplete="new-password"' + (locked && !self ? " disabled" : "") + '><button class="abtn g sm" type="button" data-e-pwsave="' + u.id + '"' + (locked && !self ? " disabled" : "") + ">Set</button></div></td>" +
            '<td class="acts">' + (self || locked ? "" : '<button class="abtn sm ' + (u.active ? "g" : "") + '" type="button" data-e-active="' + u.id + '" data-v="' + (u.active ? 0 : 1) + '">' + (u.active ? "Disable" : "Enable") + "</button>") +
            (isAdmin && !self ? ' <button class="abtn r sm" type="button" data-e-del="' + u.id + '">Delete</button>' : "") + "</td></tr>";
        });
        h += '</tbody></table></div><p class="msg" id="tem"></p>';
      }

      if (tab === "roles") {
        h += isAdmin ? '<div class="bar"><button class="abtn" type="button" id="rnew">+ New role</button><span class="muted2">Example: HR Executive, Sr HR Manager, Sales Executive, Support.</span></div>'
          : '<p class="note">Only the admin can create or change roles. You can give team members any role whose rights you have yourself.</p>';
        h += '<div class="roles">' + d.roles.map(function (r) {
          return '<div class="card role" data-role="' + r.id + '"><div class="role-top"><div><h3>' + esc(r.name) + '</h3><span class="muted2">' + esc(r.description || "") + "</span></div>" +
            '<span class="pill">' + r.users + (r.users === 1 ? " person" : " people") + "</span></div>" +
            '<div class="role-rights">' + (r.perms.length ? r.perms.map(function (p) {
              var c = d.catalog.filter(function (x) { return x.key === p; })[0]; return '<span class="rtag">' + esc(c ? c.label : p) + "</span>";
            }).join("") : '<span class="muted2">No rights yet</span>') + "</div>" +
            (isAdmin ? '<div class="bar end"><button class="abtn g sm" type="button" data-r-edit="' + r.id + '">Edit</button><button class="abtn r sm" type="button" data-r-del="' + r.id + '">Delete</button></div>' : "") + "</div>";
        }).join("") + "</div>" + '<p class="msg" id="rmsg"></p>';
      }

      if (tab === "clients") {
        h += '<div class="card"><h3>Add a client</h3><form class="frm" id="fc" autocomplete="off">' +
          '<label>Username<input name="username" required placeholder="e.g. acme"></label><label>Company<input name="company" required></label>' +
          '<label>Contact person<input name="contact_name"></label><label>Phone<input name="phone"></label><label>Email<input name="email" type="email"></label>' +
          '<label>Password (min 8)<input name="password" type="password" required autocomplete="new-password"></label>' +
          '<label class="wide">Notes<input name="notes" placeholder="plan, services, anything useful"></label>' +
          '<button class="abtn" type="submit">Create client login</button></form><p class="msg" id="fcm"></p></div>';
        h += '<div class="tblw"><table class="tbl"><thead><tr><th>Client</th><th>Contact</th><th class="num">Unpaid</th><th>Status</th><th>Password</th><th class="acts">Actions</th></tr></thead><tbody>';
        if (!d.clients.length) h += '<tr><td colspan="6" class="empty">No clients yet.</td></tr>';
        d.clients.forEach(function (u) {
          h += "<tr><td><b>" + esc(u.company) + '</b><br><span class="muted2">' + esc(u.username) + (u.notes ? " · " + esc(u.notes) : "") + "</span></td><td>" + esc(u.contact_name) +
            (u.phone ? '<br><a href="tel:' + esc(u.phone) + '">' + esc(u.phone) + "</a>" : "") + (u.email ? '<br><span class="muted2">' + esc(u.email) + "</span>" : "") +
            '</td><td class="num">' + inr(u.due) + "</td><td>" + (u.active ? '<span class="pill good">Active</span>' : '<span class="pill off">Disabled</span>') +
            '</td><td><div class="pwbox"><input type="password" data-c-pw="' + u.id + '" placeholder="New password" autocomplete="new-password"><button class="abtn g sm" type="button" data-c-pwsave="' + u.id + '">Set</button></div></td>' +
            '<td class="acts"><button class="abtn sm ' + (u.active ? "g" : "") + '" type="button" data-c-active="' + u.id + '" data-v="' + (u.active ? 0 : 1) + '">' + (u.active ? "Disable" : "Enable") + "</button>" +
            (isAdmin ? ' <button class="abtn r sm" type="button" data-c-del="' + u.id + '">Delete</button>' : "") + "</td></tr>";
        });
        h += '</tbody></table></div><p class="msg" id="tcm"></p>';
      }
      main.innerHTML = h;
      function again() { VIEWS.users(tab); }
      function msgEl() { return document.getElementById(tab === "team" ? "tem" : tab === "roles" ? "rmsg" : "tcm"); }

      function create(formId, path, msgId, fix) {
        var f = document.getElementById(formId); if (!f) return;
        f.addEventListener("submit", function (e) {
          e.preventDefault();
          var body = formData(f); if (fix) fix(body);
          call("POST", path, body).then(function () { say(document.getElementById(msgId), true, "Created. Share the username and password with them."); setTimeout(again, 900); })
            .catch(function (er) { say(document.getElementById(msgId), false, er.message); });
        });
      }
      create("fe", "/admin/employees", "fem", function (b) { b.role_id = b.role_id === "" || b.role_id == null ? null : Number(b.role_id); });
      create("fc", "/admin/clients", "fcm");

      function editRole(r) {
        var m = modal('<div class="cdrawer-top"><b style="font-size:17px">' + (r ? "Edit role" : "New role") + '</b><button class="abtn g" type="button" data-close>Close</button></div>' +
          '<form id="rform" class="rform"><label>Role name<input name="name" required maxlength="60" value="' + esc(r ? r.name : "") + '" placeholder="e.g. Sr HR Manager"></label>' +
          '<label>Short description<input name="description" maxlength="200" value="' + esc(r ? r.description || "" : "") + '" placeholder="What this person does"></label>' +
          "<h4>Rights</h4>" + rightsGrid(d.catalog, r ? r.perms : [], [], "perm") +
          '<div class="bar end"><button class="abtn" type="submit">Save role</button></div><p class="msg" id="rfm"></p></form>');
        m.querySelector("#rform").addEventListener("submit", function (e) {
          e.preventDefault();
          var f = e.target, perms = Array.prototype.map.call(f.querySelectorAll("input[name=perm]:checked"), function (c) { return c.value; });
          var body = { name: f.name.value.trim(), description: f.description.value.trim(), perms: perms };
          (r ? call("PATCH", "/admin/roles/" + r.id, body) : call("POST", "/admin/roles", body))
            .then(function () { m.remove(); again(); }).catch(function (er) { say(m.querySelector("#rfm"), false, er.message); });
        });
      }
      function editRights(u) {
        var role = u.role_id ? roleById[u.role_id] : null, base = role ? role.perms : u.rights.filter(function (p) { return u.extra.indexOf(p) < 0; });
        var m = modal('<div class="cdrawer-top"><div><b style="font-size:17px">' + esc(u.name || u.username) + '</b><br><span class="muted2">Role: ' + esc(u.role_name) +
          '</span></div><button class="abtn g" type="button" data-close>Close</button></div>' +
          '<p class="muted2">Rights from the role are fixed here (change the role or edit the role itself). Tick extra rights for this person only.</p>' +
          '<form id="xform">' + rightsGrid(d.catalog, u.extra, base, "extra") +
          '<div class="bar end"><button class="abtn" type="submit">Save rights</button></div><p class="msg" id="xfm"></p></form>');
        if (!isAdmin) m.querySelectorAll("input[name=extra]").forEach(function (c) { if (d.me.perms.indexOf(c.value) < 0 && !c.checked) c.disabled = true; });
        m.querySelector("#xform").addEventListener("submit", function (e) {
          e.preventDefault();
          var extra = Array.prototype.map.call(e.target.querySelectorAll("input[name=extra]:checked:not(:disabled)"), function (c) { return c.value; });
          call("PATCH", "/admin/employees/" + u.id, { perms: extra }).then(function () { m.remove(); again(); })
            .catch(function (er) { say(m.querySelector("#xfm"), false, er.message); });
        });
      }

      main.onchange = function (e) {
        var id = e.target.getAttribute("data-e-role"); if (!id) return;
        var v = e.target.value; if (v === "") return;
        call("PATCH", "/admin/employees/" + id, { role_id: Number(v) }).then(function () { say(msgEl(), true, "Role updated. They see the change the next time they open the portal."); setTimeout(again, 700); })
          .catch(function (er) { say(msgEl(), false, er.message); });
      };
      function setPw(kind, id) {
        var inp = main.querySelector("[data-" + kind + '-pw="' + id + '"]');
        call("PATCH", (kind === "e" ? "/admin/employees/" : "/admin/clients/") + id, { password: inp.value })
          .then(function () { inp.value = ""; say(msgEl(), true, "Password changed. They have been signed out and must use the new password."); })
          .catch(function (er) { say(msgEl(), false, er.message); });
      }
      main.onkeydown = function (e) {
        if (e.key !== "Enter") return;
        var eid = e.target.getAttribute("data-e-pw"), cid = e.target.getAttribute("data-c-pw");
        if (!eid && !cid) return;
        e.preventDefault(); setPw(eid ? "e" : "c", eid || cid);
      };
      main.onclick = function (e) {
        var t = e.target.closest("button"); if (!t) return;
        var g = function (a) { return t.getAttribute(a); };
        if (t.id === "rnew") return editRole(null);
        if (g("data-r-edit")) return editRole(roleById[g("data-r-edit")]);
        if (g("data-r-del")) {
          var r = roleById[g("data-r-del")];
          if (!confirm("Delete the role \"" + r.name + "\"?")) return;
          return call("DELETE", "/admin/roles/" + r.id).then(again).catch(function (er) { say(msgEl(), false, er.message); });
        }
        if (g("data-e-rights")) return editRights(d.employees.filter(function (u) { return u.id === Number(g("data-e-rights")); })[0]);
        if (g("data-e-pwsave")) return setPw("e", g("data-e-pwsave"));
        if (g("data-c-pwsave")) return setPw("c", g("data-c-pwsave"));
        if (g("data-e-del") || g("data-c-del")) {
          var emp = !!g("data-e-del"), uid = g("data-e-del") || g("data-c-del");
          if (!confirmDel(emp ? "this team member's login" : "this client's login")) return;
          return call("DELETE", (emp ? "/admin/employees/" : "/admin/clients/") + uid).then(again).catch(function (er) { say(msgEl(), false, er.message); });
        }
        var eid = g("data-e-active"), cid = g("data-c-active");
        if (!eid && !cid) return;
        call("PATCH", (eid ? "/admin/employees/" + eid : "/admin/clients/" + cid), { active: g("data-v") === "1" })
          .then(again).catch(function (er) { say(msgEl(), false, er.message); });
      };
    }).catch(fail);
  };

  VIEWS.docs = function () {
    if (!window.ATE_DOCS) { main.innerHTML = '<p class="empty">Module did not load. Refresh the page.</p>'; return; }
    window.ATE_DOCS({ main: main, call: call, get: get, esc: esc, inr: inr, num: num, day: day, say: say, head: head, kpi: kpi,
                      loading: loading, fail: fail, api: API, me: ME });
  };

  VIEWS.billing = function () {
    if (!window.ATE_BILLING) { main.innerHTML = '<p class="empty">Billing module did not load. Refresh the page.</p>'; return; }
    window.ATE_BILLING({ main: main, call: call, get: get, esc: esc, inr: inr, num: num, day: day, say: say, head: head, kpi: kpi,
                         loading: loading, fail: fail, api: API, me: ME });
  };

  VIEWS.licenses = function () {
    if (!window.ATE_LICENSES) { main.innerHTML = '<p class="empty">Licenses module did not load. Refresh the page.</p>'; return; }
    window.ATE_LICENSES({ main: main, call: call, get: get, esc: esc, inr: inr, num: num, day: day, say: say, head: head, kpi: kpi,
                          loading: loading, fail: fail, api: API, me: ME });
  };

  function hiringView(view) {
    return function (sub) {
      if (!window.ATE_HIRING) { main.innerHTML = '<p class="empty">Hiring module did not load. Refresh the page.</p>'; return; }
      window.ATE_HIRING({ main: main, call: call, get: get, esc: esc, inr: inr, num: num, day: day, when: when, say: say, head: head, kpi: kpi,
                          loading: loading, fail: fail, api: API, me: ME }, view, sub);
    };
  }
  VIEWS.hiring = hiringView("hiring");
  VIEWS.jobs = hiringView("jobs");

  VIEWS.activity = function () {
    loading();
    get("/admin/audit?limit=200").then(function (d) {
      var h = head("Activity log", "Who changed what: logins, roles, leads, conversations, hiring, invoices and more.") + '<div class="tblw"><table class="tbl"><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Detail</th></tr></thead><tbody>';
      if (!d.items.length) h += '<tr><td colspan="4" class="empty">Nothing yet.</td></tr>';
      d.items.forEach(function (x) { h += "<tr><td>" + when(x.at) + "</td><td>" + esc(x.actor) + "</td><td>" + esc(x.action) + "</td><td>" + esc(x.detail) + "</td></tr>"; });
      main.innerHTML = h + "</tbody></table></div>";
    }).catch(fail);
  };

  // ---------- start
  get("/me").then(function (d) {
    if (!d || !d.employee) { location.replace(LOGIN); return; }
    ME = d.employee;
    return get("/hr/me").then(function (h) { ME.perms = h.perms || []; ME.role_name = h.role_name; }, function () { ME.perms = []; }).then(function () {
      buildNav();
      loadBell();
      setInterval(loadBell, 60000);
      window.addEventListener("hashchange", route);
      route();
    });
  }).catch(function () { location.replace(LOGIN); });
})();
