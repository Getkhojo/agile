/* Agile Tech Expert - staff portal: HRMS (attendance, leave, approvals, pay, tasks, tickets, policies, employees).
   Loaded by admin.js, which calls window.ATE_HRMS(kit, view, sub). */
(function () {
  "use strict";
  var K = null;
  function $(id) { return document.getElementById(id); }
  function has(p) { return (K.me.perms || []).indexOf(p) >= 0; }
  function isAdmin() { return K.me.role === "admin"; }
  function opt(v, l, sel) { return '<option value="' + K.esc(v) + '"' + (sel ? " selected" : "") + ">" + K.esc(l) + "</option>"; }
  function pill(t, c) { return '<span class="pill ' + (c || "") + '">' + K.esc(t) + "</span>"; }
  function ym(d) { d = d || new Date(); return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2); }
  function ymd(d) { d = d || new Date(); return ym(d) + "-" + ("0" + d.getDate()).slice(-2); }
  function dmy(s) { if (!s) return ""; var d = new Date(s + (s.length === 10 ? "T00:00:00" : "")); return isNaN(d) ? K.esc(s) : d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }); }
  function monthName(m) { var d = new Date(m + "-01T00:00:00"); return d.toLocaleDateString("en-IN", { month: "long", year: "numeric" }); }
  function fmtNum(n) { return Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 }); }
  function name(x) { return x ? (x.name || x.username || "") : ""; }
  function put(path, file) {
    return fetch(K.api + path, { method: "PUT", credentials: "include", headers: { "Content-Type": "application/octet-stream", "X-Device": window.ATE_DEVICE ? window.ATE_DEVICE() : "" }, body: file })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.detail || "Upload failed (" + r.status + ")."); return d; }); });
  }
  function postRaw(path, text) {
    return fetch(K.api + path, { method: "POST", credentials: "include", headers: { "Content-Type": "text/csv", "X-Device": window.ATE_DEVICE ? window.ATE_DEVICE() : "" }, body: text })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.detail || "Failed (" + r.status + ")."); return d; }); });
  }
  function modal(html, wide) {
    var m = document.createElement("div");
    m.className = "cdrawer amodal" + (wide ? " wide" : "");
    m.innerHTML = '<div class="cdrawer-in">' + html + "</div>";
    document.body.appendChild(m);
    m.addEventListener("click", function (e) { if (e.target === m || e.target.hasAttribute("data-close")) m.remove(); });
    // close with Escape or when the page changes
    function gone() { m.remove(); window.removeEventListener("hashchange", gone); document.removeEventListener("keydown", esc1); }
    function esc1(e) { if (e.key === "Escape" && document.body.contains(m) && m === document.querySelector(".amodal:last-of-type")) gone(); }
    window.addEventListener("hashchange", gone);
    document.addEventListener("keydown", esc1);
    return m;
  }
  function top(title, sub, right) {
    return '<div class="vtop"><div>' + K.head(title, sub) + "</div>" + (right ? '<div class="vtop-r">' + right + "</div>" : "") + "</div>";
  }
  var ST = { present: ["Present", "good"], half_day: ["Half day", "warn"], absent: ["Absent", "bad"], leave: ["On leave", "voice"], off: ["Weekly off / holiday", "off"] };
  var LST = { pending: "warn", approved: "good", rejected: "bad", cancelled: "off" };
  var TST = { open: "", in_progress: "voice", done: "good", cancelled: "off", waiting: "warn", resolved: "good", closed: "off" };
  var PRI = { low: "off", normal: "", high: "warn", urgent: "bad" };
  function lbl(s) { return String(s || "").replace(/_/g, " ").replace(/^./, function (c) { return c.toUpperCase(); }); }

  // ================================================================ My attendance
  function locate() {
    return new Promise(function (ok) {
      if (!navigator.geolocation) return ok({});
      navigator.geolocation.getCurrentPosition(function (p) { ok({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: Math.round(p.coords.accuracy) }); },
        function () { ok({}); }, { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 });
    });
  }
  function mapLink(lat, lng) { return lat != null ? ' <a href="https://www.google.com/maps?q=' + lat + "," + lng + '" target="_blank" rel="noopener">map</a>' : ""; }
  function where(a, k) {
    if (!a || !a[k + "_place"] && !a[k + "_ip"]) return "";
    return '<span class="muted2">' + K.esc(a[k + "_place"] || "") + (a[k + "_ip"] ? " · IP " + K.esc(a[k + "_ip"]) : "") + mapLink(a[k + "_lat"], a[k + "_lng"]) + "</span>";
  }
  function attendance(sub) {
    var month = /^\d{4}-\d{2}$/.test(sub) ? sub : ym();
    K.loading();
    K.get("/hrms/attendance?month=" + month).then(function (d) {
      var t = d.today, s = d.summary;
      var h = top("My attendance", "Check in when you start work and check out when you finish. Your IP address and location (if you allow it) are saved with each entry.",
        '<input type="month" id="am" value="' + month + '">');
      h += '<div class="card today"><div><small>Today, ' + new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" }) + "</small>" +
        "<b>" + (t && t.check_in ? "In " + K.esc(t.check_in) + (t.check_out ? " · Out " + K.esc(t.check_out) : "") : "Not checked in yet") + "</b>" +
        (t ? "<div>" + where(t, "in") + (t.check_out ? "<br>" + where(t, "out") : "") + "</div>" : "") + "</div>" +
        '<div class="today-b">' + (!t || !t.check_in ? '<button class="abtn big" id="cin" type="button">Check in</button>' :
          !t.check_out ? '<button class="abtn big r2" id="cout" type="button">Check out</button>' : pill("Done for today", "good")) + "</div></div>" +
        '<p class="msg" id="amsg"></p>';
      h += '<div class="kpis">' + K.kpi("Working days", fmtNum(s.working_days)) + K.kpi("Present", fmtNum(s.present), "", "good") +
        K.kpi("Paid leave", fmtNum(s.paid_leave)) + K.kpi("Unpaid leave", fmtNum(s.unpaid_leave), "", s.unpaid_leave ? "warn" : "") +
        K.kpi("Absent", fmtNum(s.absent), "days without check-in or leave", s.absent ? "warn" : "") + "</div>";
      h += '<div class="tblw"><table class="tbl"><thead><tr><th>Date</th><th>In</th><th>Out</th><th class="num">Hours</th><th>Status</th><th>Where</th><th>Source</th></tr></thead><tbody>';
      if (!d.rows.length) h += '<tr><td colspan="7" class="empty">No entries this month.</td></tr>';
      d.rows.slice().reverse().forEach(function (a) {
        var stv = ST[a.day_status] || [a.day_status, ""];
        h += "<tr><td class=\"nowrap\">" + dmy(a.day) + "</td><td>" + K.esc(a.check_in || "—") + (a.late ? " " + pill("late", "warn") : "") + "</td><td>" + K.esc(a.check_out || "—") +
          '</td><td class="num">' + (a.hours != null ? a.hours : "—") + "</td><td>" + pill(stv[0], stv[1]) + "</td><td>" + where(a, "in") + "</td><td>" + K.esc(a.source || "") + "</td></tr>";
      });
      h += "</tbody></table></div>";
      if (d.holidays.length) h += '<p class="muted2" style="margin-top:10px">Holidays this month: ' + d.holidays.map(function (x) { return dmy(x.day) + " " + K.esc(x.name); }).join(", ") + "</p>";
      K.main.innerHTML = h;
      $("am").onchange = function () { location.hash = "myattendance/" + this.value; };
      function mark(kind, btn) {
        btn.disabled = true; btn.textContent = "Getting location…";
        locate().then(function (loc) {
          return K.call("POST", "/hrms/attendance/check-" + kind, loc);
        }).then(function (r) { K.say($("amsg"), true, (kind === "in" ? "Checked in at " : "Checked out at ") + r.time + " · " + r.place + " · IP " + r.ip); setTimeout(function () { attendance(month); }, 900); })
          .catch(function (er) { btn.disabled = false; btn.textContent = kind === "in" ? "Check in" : "Check out"; K.say($("amsg"), false, er.message); });
      }
      if ($("cin")) $("cin").onclick = function () { mark("in", this); };
      if ($("cout")) $("cout").onclick = function () { mark("out", this); };
    }).catch(K.fail);
  }

  // ================================================================ Team attendance (manager / HR)
  function teamAttendance(sub) {
    var day = /^\d{4}-\d{2}-\d{2}$/.test(sub) ? sub : ymd();
    K.loading();
    K.get("/hrms/attendance/day?day=" + day).then(function (d) {
      var hr = d.hr;
      var h = top("Team attendance", hr ? "Everyone's check-in for a day. Click a row to correct it. Import the biometric machine's file below." : "Check-ins of the people who report to you.",
        '<input type="date" id="td" value="' + day + '">');
      var c = { present: 0, half_day: 0, absent: 0, leave: 0 };
      d.rows.forEach(function (r) { if (c[r.status] != null) c[r.status]++; });
      h += d.off ? '<p class="note">This day is a weekly off or holiday.</p>' : '<div class="kpis">' + K.kpi("Present", c.present, "", "good") + K.kpi("Half day", c.half_day) +
        K.kpi("On leave", c.leave) + K.kpi("Absent", c.absent, "", c.absent ? "warn" : "") + "</div>";
      h += '<div class="tblw"><table class="tbl" id="tt"><thead><tr><th>Employee</th><th>In</th><th>Out</th><th class="num">Hours</th><th>Status</th><th>Check-in from</th><th>Leave</th></tr></thead><tbody>';
      d.rows.forEach(function (r, i) {
        var a = r.att || {}, stv = ST[r.status] || [r.status, ""];
        h += '<tr class="' + (hr ? "click" : "") + '" data-i="' + i + '"><td><b>' + K.esc(name(r.employee)) + '</b><br><span class="muted2">' + K.esc(r.employee.designation || "") + "</span></td><td>" +
          K.esc(a.check_in || "—") + "</td><td>" + K.esc(a.check_out || "—") + '</td><td class="num">' + (r.hours != null ? r.hours : "—") + "</td><td>" + pill(stv[0], stv[1]) +
          "</td><td>" + where(a, "in") + "</td><td>" + (r.leave ? pill(r.leave.code + (r.leave.half_day ? " ½" : "") + (r.leave.status === "pending" ? " (pending)" : ""), "voice") : "") + "</td></tr>";
      });
      h += "</tbody></table></div><p class=\"msg\" id=\"tmsg\"></p>";
      if (hr) h += '<div class="card" style="margin-top:16px"><h3>Import from the biometric machine</h3><p class="muted2">Export a CSV from the machine software with: <b>employee code, date, in time, out time</b> ' +
        "(date as YYYY-MM-DD or DD/MM/YYYY, time as HH:MM). Set each person's employee code in Employees first. Existing check-ins are kept.</p>" +
        '<div class="bar"><input type="file" id="bio" accept=".csv,text/csv"><button class="abtn" id="bioup" type="button">Import</button></div><p class="msg" id="biomsg"></p></div>' +
        settingsCard();
      K.main.innerHTML = h;
      $("td").onchange = function () { location.hash = "teamattendance/" + this.value; };
      if (!hr) return;
      bindSettings();
      $("bioup").onclick = function () {
        var f = $("bio").files[0]; if (!f) { K.say($("biomsg"), false, "Choose the CSV file first."); return; }
        f.text().then(function (t) { return postRaw("/hrms/attendance/import", t); }).then(function (r) {
          K.say($("biomsg"), true, "Imported " + r.imported + " rows, skipped " + r.skipped + "." + (r.errors.length ? " " + r.errors.join(" · ") : ""));
        }).catch(function (er) { K.say($("biomsg"), false, er.message); });
      };
      $("tt").onclick = function (e) {
        var tr = e.target.closest("tr[data-i]"); if (!tr || e.target.closest("a")) return;
        var r = d.rows[Number(tr.getAttribute("data-i"))], a = r.att || {};
        var m = modal('<div class="cdrawer-top"><div><b style="font-size:17px">' + K.esc(name(r.employee)) + '</b><br><span class="muted2">' + dmy(day) + '</span></div><button class="abtn g" data-close type="button">Close</button></div>' +
          '<form class="frm" id="af"><label>Check in<input name="check_in" type="time" value="' + K.esc(a.check_in || "") + '"></label><label>Check out<input name="check_out" type="time" value="' + K.esc(a.check_out || "") + '"></label>' +
          '<label>Mark as<select name="status">' + opt("", "From the hours", !a.status) + opt("present", "Present", a.status === "present") + opt("half_day", "Half day", a.status === "half_day") +
          opt("absent", "Absent", a.status === "absent") + opt("leave", "On leave", a.status === "leave") + '</select></label><label class="wide">Reason for the change<input name="note" value="' + K.esc(a.note || "") + '" placeholder="e.g. forgot to check in, came at 9:35"></label></form>' +
          '<div class="bar end"><button class="abtn r" type="button" id="aclr">Clear the day</button><button class="abtn" type="button" id="asave">Save</button></div><p class="msg" id="afm"></p>');
        function send(clear) {
          var f = m.querySelector("#af"), b = { employee_id: r.employee.id, day: day, check_in: clear ? "" : f.check_in.value, check_out: clear ? "" : f.check_out.value,
            status: clear ? "" : f.status.value, note: f.note.value };
          K.call("PUT", "/hrms/attendance", b).then(function () { m.remove(); teamAttendance(day); }).catch(function (er) { K.say(m.querySelector("#afm"), false, er.message); });
        }
        m.querySelector("#asave").onclick = function () { send(false); };
        m.querySelector("#aclr").onclick = function () { if (confirm("Remove this day's entry?")) send(true); };
      };
    }).catch(K.fail);
  }
  var SET = null;
  function settingsCard() { return '<div class="card" id="setcard"><h3>Office, shift and weekly off</h3><p class="empty">Loading…</p></div>'; }
  function bindSettings() {
    K.get("/hrms/settings").then(function (d) {
      SET = d.settings;
      var S = d.settings, offs = (S.weekly_off || "").split(",");
      var days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
      $("setcard").innerHTML = "<h3>Office, shift and weekly off</h3><form class=\"frm\" id=\"sf\">" +
        '<label>Office latitude<input name="office_lat" value="' + K.esc(S.office_lat) + '"></label><label>Office longitude<input name="office_lng" value="' + K.esc(S.office_lng) + '"></label>' +
        '<label>"In office" within (metres)<input name="office_radius_m" type="number" value="' + K.esc(S.office_radius_m) + '"></label>' +
        '<label>Office internet IPs (comma separated)<input name="office_ips" value="' + K.esc(S.office_ips) + '" placeholder="e.g. 49.36.12.7"></label>' +
        '<label>Shift starts<input name="shift_start" type="time" value="' + K.esc(S.shift_start) + '"></label><label>Late after (minutes)<input name="late_after_min" type="number" value="' + K.esc(S.late_after_min) + '"></label>' +
        '<label>Full day (hours)<input name="full_day_hours" type="number" step="0.5" value="' + K.esc(S.full_day_hours) + '"></label><label>Half day from (hours)<input name="half_day_hours" type="number" step="0.5" value="' + K.esc(S.half_day_hours) + '"></label>' +
        '<div class="wide"><span class="flab">Weekly off</span><div class="chks">' + days.map(function (x, i) { return '<label class="chk"><input type="checkbox" name="wo" value="' + i + '"' + (offs.indexOf(String(i)) >= 0 ? " checked" : "") + "> " + x + "</label>"; }).join("") +
        '<label class="chk"><input type="checkbox" name="second_fourth_saturday"' + (S.second_fourth_saturday === "1" ? " checked" : "") + "> 2nd and 4th Saturday off</label></div></div></form>" +
        '<div class="bar end"><button class="abtn g" type="button" id="here">Use my current location as the office</button><button class="abtn" type="button" id="ssave">Save settings</button></div><p class="msg" id="smsg"></p>';
      var f = $("sf");
      $("here").onclick = function () { locate().then(function (l) { if (l.lat == null) { K.say($("smsg"), false, "Location not available. Allow it in the browser."); return; } f.office_lat.value = l.lat.toFixed(6); f.office_lng.value = l.lng.toFixed(6); K.say($("smsg"), true, "Filled. Press Save."); }); };
      $("ssave").onclick = function () {
        var v = {};
        ["office_lat", "office_lng", "office_radius_m", "office_ips", "shift_start", "late_after_min", "full_day_hours", "half_day_hours"].forEach(function (k) { v[k] = f[k].value.trim(); });
        v.weekly_off = Array.prototype.filter.call(f.querySelectorAll("[name=wo]"), function (c) { return c.checked; }).map(function (c) { return c.value; }).join(",");
        v.second_fourth_saturday = f.second_fourth_saturday.checked ? "1" : "0";
        K.call("PUT", "/hrms/settings", { values: v }).then(function () { K.say($("smsg"), true, "Saved."); }).catch(function (er) { K.say($("smsg"), false, er.message); });
      };
    }).catch(function (e) { $("setcard").innerHTML = '<p class="empty">' + K.esc(e.message) + "</p>"; });
  }

  // ================================================================ My leave
  function myLeave(sub) {
    var year = /^\d{4}$/.test(sub) ? Number(sub) : new Date().getFullYear();
    K.loading();
    K.get("/hrms/leave?year=" + year).then(function (d) {
      var types = d.balances.filter(function (b) { return b.active; });
      var h = top("My leave", "Your balance and requests. Requests go to " + (d.approvers.length ? K.esc(d.approvers.join(", ")) : "the admin") + " for approval; you get a notification and an email when they decide.",
        '<select id="ly">' + [year - 1, year, year + 1].map(function (y) { return opt(y, y, y === year); }).join("") + "</select>");
      h += '<div class="lbal">' + types.map(function (b) {
        return '<div class="kpi' + (b.paid && b.left <= 0 ? " warn" : "") + '"><small>' + K.esc(b.name) + " (" + K.esc(b.code) + ")</small><b>" + (b.paid ? fmtNum(b.left) : "—") +
          "</b><em>" + (b.paid ? "left of " + fmtNum(b.total) + " · used " + fmtNum(b.used) + (b.pending ? " · " + fmtNum(b.pending) + " waiting" : "") : "unpaid, no limit · used " + fmtNum(b.used)) + "</em></div>";
      }).join("") + "</div>";
      h += '<div class="card"><h3>Apply for leave</h3><form class="frm" id="lf"><label>Type<select name="type_id" required>' + types.map(function (b) { return opt(b.type_id, b.name, false); }).join("") + "</select></label>" +
        '<label>From<input name="start" type="date" required value="' + ymd() + '"></label><label>To<input name="end" type="date" required value="' + ymd() + '"></label>' +
        '<label class="chk" style="align-self:center"><input type="checkbox" name="half_day"> Half day</label><label class="wide">Reason<input name="reason" maxlength="500" placeholder="Short reason"></label>' +
        '<button class="abtn" type="submit">Send request</button></form><p class="msg" id="lmsg"></p></div>';
      h += '<div class="tblw"><table class="tbl"><thead><tr><th>Dates</th><th>Type</th><th class="num">Days</th><th>Reason</th><th>Status</th><th></th></tr></thead><tbody>';
      if (!d.items.length) h += '<tr><td colspan="6" class="empty">No leave this year.</td></tr>';
      d.items.forEach(function (l) {
        h += "<tr><td class=\"nowrap\">" + dmy(l.start) + (l.end !== l.start ? " – " + dmy(l.end) : "") + (l.half_day ? " (half)" : "") + "</td><td>" + K.esc(l.code) + '</td><td class="num">' + fmtNum(l.days) +
          "</td><td>" + K.esc(l.reason || "") + "</td><td>" + pill(lbl(l.status), LST[l.status]) + (l.decided_by && l.status !== "pending" ? '<br><span class="muted2">by ' + K.esc(l.decided_by) + (l.decision_note ? ": " + K.esc(l.decision_note) : "") + "</span>" : "") +
          '</td><td class="acts">' + (l.status === "pending" || (l.status === "approved" && l.start > ymd()) ? '<button class="abtn g sm" type="button" data-lc="' + l.id + '">Cancel</button>' : "") + "</td></tr>";
      });
      h += "</tbody></table></div>";
      K.main.innerHTML = h;
      $("ly").onchange = function () { location.hash = "myleave/" + this.value; };
      var f = $("lf");
      f.half_day.onchange = function () { if (this.checked) f.end.value = f.start.value; };
      f.start.onchange = function () { if (f.end.value < f.start.value || f.half_day.checked) f.end.value = f.start.value; };
      f.onsubmit = function (e) {
        e.preventDefault();
        K.call("POST", "/hrms/leave", { type_id: Number(f.type_id.value), start: f.start.value, end: f.end.value, half_day: f.half_day.checked, reason: f.reason.value })
          .then(function (r) { K.say($("lmsg"), true, "Sent for approval (" + r.days + " day" + (r.days === 1 ? "" : "s") + ")."); setTimeout(function () { myLeave(String(year)); }, 900); })
          .catch(function (er) { K.say($("lmsg"), false, er.message); });
      };
      K.main.onclick = function (e) {
        var id = e.target.getAttribute("data-lc"); if (!id) return;
        if (!confirm("Cancel this leave request?")) return;
        K.call("POST", "/hrms/leave/" + id + "/cancel").then(function () { myLeave(String(year)); }).catch(function (er) { alert(er.message); });
      };
    }).catch(K.fail);
  }

  // ================================================================ Approvals
  function approvalsView() {
    K.loading();
    K.get("/hrms/approvals").then(function (d) {
      var h = top("Approvals", "Leave requests from people who report to you" + (isAdmin() || has("approvals.all") ? ", and from everyone (management right)" : "") + ".");
      if (!d.items.length) h += '<div class="card"><p class="empty">Nothing waiting for you. 🎉</p></div>';
      d.items.forEach(function (l) {
        h += '<div class="card appr"><div class="appr-l"><b>' + K.esc(l.emp_name || l.emp_username) + '</b> <span class="muted2">' + K.esc(l.designation || "") + "</span><br>" +
          K.esc(l.type_name) + " · <b>" + fmtNum(l.days) + " day" + (l.days === 1 ? "" : "s") + "</b> · " + dmy(l.start) + (l.end !== l.start ? " – " + dmy(l.end) : "") + (l.half_day ? " (half day)" : "") +
          (l.reason ? '<br><span class="muted2">“' + K.esc(l.reason) + "”</span>" : "") + '<br><span class="muted2">Balance after this: ' + fmtNum(l.balance_left) + "</span></div>" +
          '<div class="appr-r"><input placeholder="Note (optional)" data-n="' + l.id + '"><button class="abtn r sm" type="button" data-rej="' + l.id + '">Reject</button><button class="abtn sm" type="button" data-ok="' + l.id + '">Approve</button></div></div>';
      });
      if (d.recent.length) {
        h += '<h3 class="sech">Decided by you recently</h3><div class="tblw"><table class="tbl"><thead><tr><th>Employee</th><th>Leave</th><th>Dates</th><th>Decision</th></tr></thead><tbody>' +
          d.recent.map(function (l) { return "<tr><td>" + K.esc(l.emp_name || l.emp_username) + "</td><td>" + K.esc(l.code) + " · " + fmtNum(l.days) + "</td><td>" + dmy(l.start) + "</td><td>" + pill(lbl(l.status), LST[l.status]) + "</td></tr>"; }).join("") + "</tbody></table></div>";
      }
      K.main.innerHTML = h + '<p class="msg" id="apm"></p>';
      K.main.onclick = function (e) {
        var id = e.target.getAttribute("data-ok") || e.target.getAttribute("data-rej"); if (!id) return;
        var note = (K.main.querySelector('[data-n="' + id + '"]') || {}).value || "";
        K.call("POST", "/hrms/leave/" + id + "/decide", { approve: e.target.hasAttribute("data-ok"), note: note }).then(approvalsView).catch(function (er) { K.say($("apm"), false, er.message); });
      };
    }).catch(K.fail);
  }

  // ================================================================ Leave setup (HR)
  function leaveAdmin(sub) {
    var year = /^\d{4}$/.test(sub) ? Number(sub) : new Date().getFullYear();
    K.loading();
    Promise.all([K.get("/hrms/leave-types"), K.get("/hrms/leave/all?year=" + year), K.get("/hrms/settings")]).then(function (res) {
      var types = res[0].items, all = res[1], hol = res[2].holidays;
      var act = types.filter(function (t) { return t.active; });
      var h = top("Leave setup", "Leave types, yearly quota and holidays. Every change shows at once in everyone's balance.",
        '<select id="ly">' + [year - 1, year, year + 1].map(function (y) { return opt(y, y, y === year); }).join("") + "</select>");
      h += '<div class="card"><div class="cardh"><h3>Leave types</h3><button class="abtn sm" type="button" id="ltnew">+ New leave type</button></div><div class="tblw"><table class="tbl"><thead><tr><th>Code</th><th>Name</th><th class="num">Days a year</th><th>Paid</th><th>Half day</th><th class="num">Carry forward max</th><th>Active</th><th class="acts"></th></tr></thead><tbody>' +
        types.map(function (t) {
          return "<tr><td><b>" + K.esc(t.code) + "</b></td><td>" + K.esc(t.name) + '</td><td class="num">' + (t.paid ? fmtNum(t.quota) : "no limit") + "</td><td>" + (t.paid ? "Yes" : "No") + "</td><td>" + (t.half_day ? "Yes" : "No") +
            '</td><td class="num">' + fmtNum(t.carry_max) + "</td><td>" + (t.active ? pill("Active", "good") : pill("Off", "off")) + '</td><td class="acts"><button class="abtn g sm" type="button" data-lt="' + t.id + '">Edit</button>' +
            (t.used_in ? "" : ' <button class="abtn r sm" type="button" data-ltdel="' + t.id + '">Delete</button>') + "</td></tr>";
        }).join("") + "</tbody></table></div></div>";
      h += '<div class="card"><h3>Holidays</h3><form class="bar" id="hf"><input type="date" name="day" required><input name="name" placeholder="Holiday name" required><button class="abtn" type="submit">Add holiday</button></form>' +
        '<div class="chips2">' + (hol.length ? hol.map(function (x) { return '<span class="hchip">' + dmy(x.day) + " · " + K.esc(x.name) + '<button type="button" data-hdel="' + x.id + '" title="Remove">×</button></span>'; }).join("") : '<span class="muted2">No holidays added yet.</span>') + "</div></div>";
      h += '<div class="card"><h3>Everyone\'s balance ' + year + '</h3><div class="tblw"><table class="tbl"><thead><tr><th>Employee</th>' + act.map(function (t) { return '<th class="num">' + K.esc(t.code) + (t.paid ? " left" : " used") + "</th>"; }).join("") + '<th class="acts"></th></tr></thead><tbody>' +
        all.people.map(function (p) {
          return "<tr><td><b>" + K.esc(name(p.employee)) + '</b><br><span class="muted2">' + K.esc(p.employee.designation || "") + "</span></td>" + act.map(function (t) {
            var b = p.balances.filter(function (x) { return x.type_id === t.id; })[0] || {};
            return '<td class="num">' + (t.paid ? fmtNum(b.left) + '<br><span class="muted2">of ' + fmtNum(b.total) + "</span>" : fmtNum(b.used) + ' <span class="muted2">used</span>') + "</td>";
          }).join("") + '<td class="acts"><button class="abtn g sm" type="button" data-adj="' + p.employee.id + '">Add / remove days</button></td></tr>';
        }).join("") + "</tbody></table></div></div>";
      h += '<div class="card"><h3>All requests ' + year + '</h3><div class="tblw"><table class="tbl"><thead><tr><th>Employee</th><th>Leave</th><th>Dates</th><th>Status</th><th class="acts"></th></tr></thead><tbody>' +
        (all.requests.length ? all.requests.map(function (l) {
          return "<tr><td>" + K.esc(l.emp_name || l.emp_username) + "</td><td>" + K.esc(l.code) + " · " + fmtNum(l.days) + "</td><td>" + dmy(l.start) + (l.end !== l.start ? " – " + dmy(l.end) : "") + "</td><td>" + pill(lbl(l.status), LST[l.status]) +
            (l.decided_by ? ' <span class="muted2">' + K.esc(l.decided_by) + "</span>" : "") + '</td><td class="acts">' + (l.status === "pending" || l.status === "approved" ? '<button class="abtn g sm" type="button" data-lcan="' + l.id + '">Cancel</button>' : "") + "</td></tr>";
        }).join("") : '<tr><td colspan="5" class="empty">No requests.</td></tr>') + "</tbody></table></div></div><p class=\"msg\" id=\"lam\"></p>";
      K.main.innerHTML = h;
      var again = function () { leaveAdmin(String(year)); };
      $("ly").onchange = function () { location.hash = "leavesetup/" + this.value; };
      $("hf").onsubmit = function (e) { e.preventDefault(); K.call("POST", "/hrms/holidays", { day: this.day.value, name: this.name.value }).then(again).catch(function (er) { K.say($("lam"), false, er.message); }); };
      function editType(t) {
        t = t || { code: "", name: "", quota: 0, paid: 1, half_day: 1, carry_max: 0, active: 1 };
        var m = modal('<div class="cdrawer-top"><b style="font-size:17px">' + (t.id ? "Edit leave type" : "New leave type") + '</b><button class="abtn g" data-close type="button">Close</button></div>' +
          '<form class="frm" id="tf"><label>Code<input name="code" maxlength="8" required value="' + K.esc(t.code) + '" placeholder="e.g. CL"></label><label>Name<input name="name" required value="' + K.esc(t.name) + '" placeholder="Casual leave"></label>' +
          '<label>Days a year<input name="quota" type="number" step="0.5" min="0" value="' + t.quota + '"></label><label>Carry forward max<input name="carry_max" type="number" step="0.5" min="0" value="' + t.carry_max + '"></label>' +
          '<label class="chk"><input type="checkbox" name="paid"' + (t.paid ? " checked" : "") + "> Paid (counts against the yearly days)</label>" +
          '<label class="chk"><input type="checkbox" name="half_day"' + (t.half_day ? " checked" : "") + "> Half day allowed</label>" +
          '<label class="chk"><input type="checkbox" name="active"' + (t.active ? " checked" : "") + "> Active (people can apply)</label></form>" +
          '<div class="bar end"><button class="abtn" type="button" id="tsave">Save</button></div><p class="msg" id="tfm"></p>');
        m.querySelector("#tsave").onclick = function () {
          var f = m.querySelector("#tf");
          var b = { code: f.code.value, name: f.name.value, quota: Number(f.quota.value || 0), carry_max: Number(f.carry_max.value || 0), paid: f.paid.checked, half_day: f.half_day.checked, active: f.active.checked };
          (t.id ? K.call("PATCH", "/hrms/leave-types/" + t.id, b) : K.call("POST", "/hrms/leave-types", b)).then(function () { m.remove(); again(); }).catch(function (er) { K.say(m.querySelector("#tfm"), false, er.message); });
        };
      }
      function adjust(emp) {
        var p = all.people.filter(function (x) { return x.employee.id === emp; })[0];
        var m = modal('<div class="cdrawer-top"><div><b style="font-size:17px">' + K.esc(name(p.employee)) + '</b><br><span class="muted2">Change the balance for ' + year + '</span></div><button class="abtn g" data-close type="button">Close</button></div>' +
          '<form class="frm" id="jf"><label>Leave type<select name="type_id">' + act.filter(function (t) { return t.paid; }).map(function (t) { return opt(t.id, t.name, false); }).join("") + "</select></label>" +
          '<label>Days (+ to add, − to remove)<input name="days" type="number" step="0.5" required placeholder="e.g. 3 or -1"></label><label class="wide">Reason<input name="note" placeholder="e.g. carry forward from last year" required></label></form>' +
          '<div class="bar end"><button class="abtn" type="button" id="jsave">Save</button></div><p class="msg" id="jfm"></p>');
        m.querySelector("#jsave").onclick = function () {
          var f = m.querySelector("#jf");
          K.call("POST", "/hrms/leave/adjust", { employee_id: emp, type_id: Number(f.type_id.value), year: year, days: Number(f.days.value), note: f.note.value })
            .then(function () { m.remove(); again(); }).catch(function (er) { K.say(m.querySelector("#jfm"), false, er.message); });
        };
      }
      K.main.onclick = function (e) {
        var t = e.target, g = function (a) { return t.getAttribute(a); };
        if (t.id === "ltnew") return editType(null);
        if (g("data-lt")) return editType(types.filter(function (x) { return x.id === Number(g("data-lt")); })[0]);
        if (g("data-ltdel") && confirm("Delete this leave type?")) return K.call("DELETE", "/hrms/leave-types/" + g("data-ltdel")).then(again).catch(function (er) { K.say($("lam"), false, er.message); });
        if (g("data-hdel") && confirm("Remove this holiday?")) return K.call("DELETE", "/hrms/holidays/" + g("data-hdel")).then(again);
        if (g("data-adj")) return adjust(Number(g("data-adj")));
        if (g("data-lcan") && confirm("Cancel this leave?")) return K.call("POST", "/hrms/leave/" + g("data-lcan") + "/cancel").then(again).catch(function (er) { K.say($("lam"), false, er.message); });
      };
    }).catch(K.fail);
  }

  // ================================================================ My pay
  function myPay() {
    K.loading();
    K.get("/hrms/mypay").then(function (d) {
      var h = top("My pay", "Your payslips and Form 16. Open a payslip to see or download the PDF.");
      if (d.ctc_annual) h += '<div class="kpis">' + K.kpi("Annual CTC", K.inr(d.ctc_annual)) + "</div>";
      h += '<div class="card"><h3>Payslips</h3>' + (d.payslips.length ? '<div class="tblw"><table class="tbl"><thead><tr><th>Month</th><th class="num">Gross</th><th class="num">Deductions</th><th class="num">Net pay</th><th class="num">Paid days</th><th class="acts"></th></tr></thead><tbody>' +
        d.payslips.map(function (s) {
          return "<tr><td><b>" + monthName(s.month) + '</b></td><td class="num">' + K.inr(s.gross) + '</td><td class="num">' + K.inr(s.deductions) + '</td><td class="num"><b>' + K.inr(s.net) + '</b></td><td class="num">' + fmtNum(s.data.paid_days) +
            '</td><td class="acts"><a class="abtn sm" target="_blank" rel="noopener" href="' + K.api + "/hrms/payslips/" + s.id + '/pdf">Payslip PDF</a></td></tr>';
        }).join("") + "</tbody></table></div>" : '<p class="empty">No payslips yet.</p>') + "</div>";
      h += '<div class="card"><h3>Form 16</h3>' + (d.form16.length ? '<div class="tblw"><table class="tbl"><thead><tr><th>Financial year</th><th>Part</th><th>Added</th><th class="acts"></th></tr></thead><tbody>' +
        d.form16.map(function (f) { return "<tr><td><b>" + K.esc(f.fy) + "</b></td><td>" + K.esc(f.part) + "</td><td>" + K.when(f.at) + '</td><td class="acts"><a class="abtn sm" href="' + K.api + "/hrms/form16/" + f.id + '/file">Download</a></td></tr>'; }).join("") +
        "</tbody></table></div>" : '<p class="empty">No Form 16 yet. HR adds it after the financial year ends.</p>') + "</div>";
      K.main.innerHTML = h;
    }).catch(K.fail);
  }

  // ================================================================ Payroll (HR)
  function payroll(sub) {
    var month = /^\d{4}-\d{2}$/.test(sub) ? sub : ym();
    K.loading();
    K.get("/hrms/payroll?month=" + month).then(function (d) {
      var made = d.people.filter(function (p) { return p.payslip; }), pub = made.filter(function (p) { return p.payslip.status === "published"; });
      var h = top("Payroll", "Set each person's CTC once; the salary breakup and monthly payslip are worked out from it and from attendance and leave. Change anything before publishing.",
        '<input type="month" id="pm" value="' + month + '">');
      h += '<div class="kpis">' + K.kpi("People with salary", d.people.filter(function (p) { return p.structure; }).length + " / " + d.people.filter(function (p) { return p.employee.active; }).length) +
        K.kpi("Payslips made", made.length) + K.kpi("Published", pub.length, "", "good") + K.kpi("Net pay total", K.inr(made.reduce(function (a, p) { return a + p.payslip.net; }, 0))) + "</div>";
      h += '<div class="bar"><button class="abtn" type="button" id="prun">Make payslips for ' + monthName(month) + '</button><button class="abtn g" type="button" id="ppuball"' + (made.length > pub.length ? "" : " disabled") + '>Publish all drafts</button>' +
        '<span class="muted2">Making again updates drafts from the latest attendance; published ones stay as they are.</span></div>';
      h += '<div class="tblw"><table class="tbl"><thead><tr><th>Employee</th><th class="num">Annual CTC</th><th class="num">Paid days</th><th class="num">Gross</th><th class="num">Net</th><th>Payslip</th><th class="acts">Actions</th></tr></thead><tbody>';
      d.people.forEach(function (p, i) {
        var s = p.payslip;
        h += '<tr data-i="' + i + '"><td><b>' + K.esc(name(p.employee)) + "</b>" + (p.employee.active ? "" : " " + pill("left", "off")) + '<br><span class="muted2">' + K.esc(p.employee.designation || "") + '</span></td><td class="num">' +
          (p.structure ? K.inr(p.structure.ctc_annual) : '<span class="muted2">not set</span>') + '</td><td class="num">' + (s ? fmtNum(s.data.paid_days) + " / " + s.data.month_days : "—") + '</td><td class="num">' + (s ? K.inr(s.gross) : "—") +
          '</td><td class="num">' + (s ? "<b>" + K.inr(s.net) + "</b>" : "—") + "</td><td>" + (s ? pill(s.status === "published" ? "Published" : "Draft", s.status === "published" ? "good" : "warn") : "") + '</td><td class="acts">' +
          '<button class="abtn g sm" type="button" data-sal="' + i + '">Salary</button> ' +
          (s ? '<button class="abtn g sm" type="button" data-slip="' + i + '">' + (s.status === "published" ? "View" : "Edit") + '</button> <a class="abtn g sm" target="_blank" rel="noopener" href="' + K.api + "/hrms/payslips/" + s.id + '/pdf">PDF</a> ' +
            (s.status === "published" ? '<button class="abtn g sm" type="button" data-unpub="' + s.id + '">Unpublish</button>' : '<button class="abtn sm" type="button" data-pub="' + s.id + '">Publish</button>') : "") +
          ' <button class="abtn g sm" type="button" data-f16="' + i + '">Form 16</button></td></tr>';
      });
      h += '</tbody></table></div><p class="msg" id="pmsg"></p>';
      h += '<details class="card more"><summary>Payroll rates (PF, ESI, professional tax, salary split)</summary><form class="frm" id="prf">' +
        [["basic_pct", "Basic % of CTC"], ["hra_pct", "HRA % of basic"], ["pf_rate", "PF %"], ["pf_wage_cap", "PF wage limit ₹"], ["esi_limit", "ESI up to gross ₹"], ["esi_emp_rate", "ESI employee %"], ["esi_er_rate", "ESI employer %"], ["pt_monthly", "Professional tax ₹ a month"]]
          .map(function (x) { return "<label>" + x[1] + '<input name="' + x[0] + '" type="number" step="0.01" value="' + K.esc(d.settings[x[0]]) + '"></label>'; }).join("") +
        '<label class="chk"><input type="checkbox" name="pf_on"' + (d.settings.pf_on === "1" ? " checked" : "") + '> PF on</label><label class="chk"><input type="checkbox" name="esi_on"' + (d.settings.esi_on === "1" ? " checked" : "") + "> ESI on</label></form>" +
        '<div class="bar end"><button class="abtn" type="button" id="prsave">Save rates</button></div><p class="msg" id="prm"></p></details>';
      K.main.innerHTML = h;
      var again = function () { payroll(month); };
      $("pm").onchange = function () { location.hash = "payroll/" + this.value; };
      $("prun").onclick = function () {
        this.disabled = true;
        K.call("POST", "/hrms/payroll/run", { month: month }).then(function (r) {
          var no = r.skipped.filter(function (x) { return x.why === "no salary set"; }).length;
          K.say($("pmsg"), true, r.made + " payslips made." + (no ? " " + no + " people have no salary set." : "")); setTimeout(again, 1000);
        }).catch(function (er) { K.say($("pmsg"), false, er.message); });
      };
      $("ppuball").onclick = function () {
        if (!confirm("Publish all draft payslips of " + monthName(month) + "? Each person gets a notification and an email.")) return;
        Promise.all(made.filter(function (p) { return p.payslip.status !== "published"; }).map(function (p) { return K.call("POST", "/hrms/payslips/" + p.payslip.id + "/publish"); })).then(again);
      };
      $("prsave").onclick = function () {
        var f = $("prf"), v = {};
        ["basic_pct", "hra_pct", "pf_rate", "pf_wage_cap", "esi_limit", "esi_emp_rate", "esi_er_rate", "pt_monthly"].forEach(function (k) { v[k] = f[k].value; });
        v.pf_on = f.pf_on.checked ? "1" : "0"; v.esi_on = f.esi_on.checked ? "1" : "0";
        K.call("PUT", "/hrms/settings", { values: v }).then(function () { K.say($("prm"), true, "Saved. Make the payslips again to use the new rates."); }).catch(function (er) { K.say($("prm"), false, er.message); });
      };
      K.main.onclick = function (e) {
        var t = e.target.closest("button"); if (!t) return;
        var g = function (a) { return t.getAttribute(a); };
        if (g("data-sal")) return salary(d.people[Number(g("data-sal"))], again);
        if (g("data-slip")) return slipEdit(d.people[Number(g("data-slip"))], again);
        if (g("data-f16")) return form16(d.people[Number(g("data-f16"))]);
        if (g("data-pub")) return K.call("POST", "/hrms/payslips/" + g("data-pub") + "/publish").then(again);
        if (g("data-unpub")) return K.call("POST", "/hrms/payslips/" + g("data-unpub") + "/unpublish").then(again);
      };
    }).catch(K.fail);
  }
  function breakup(p) {
    if (!p) return "";
    var g = 0, dd = 0;
    var e = Object.keys(p.earnings).map(function (k) { g += p.earnings[k]; return "<tr><td>" + K.esc(k) + '</td><td class="num">' + K.inr(p.earnings[k]) + "</td></tr>"; }).join("");
    var x = Object.keys(p.deductions).map(function (k) { dd += p.deductions[k]; return "<tr><td>" + K.esc(k) + '</td><td class="num">' + K.inr(p.deductions[k]) + "</td></tr>"; }).join("");
    return '<div class="split2"><table class="tbl mini"><thead><tr><th>Earnings a month</th><th class="num"></th></tr></thead><tbody>' + e + '<tr class="tot"><td>Gross</td><td class="num">' + K.inr(g) + "</td></tr></tbody></table>" +
      '<table class="tbl mini"><thead><tr><th>Deductions a month</th><th class="num"></th></tr></thead><tbody>' + (x || '<tr><td class="muted2">None</td><td></td></tr>') + '<tr class="tot"><td>Net pay</td><td class="num">' + K.inr(g - dd) + "</td></tr></tbody></table></div>" +
      (p.employer && Object.keys(p.employer).length ? '<p class="muted2">Company pays on top (inside CTC): ' + Object.keys(p.employer).map(function (k) { return K.esc(k) + " " + K.inr(p.employer[k]); }).join(", ") + "</p>" : "");
  }
  function salary(p, after) {
    var s = p.structure || { ctc_annual: "", basic_pct: null, hra_pct: null, pf: 1, esi: 1, pt_monthly: null, tds_monthly: 0 };
    var m = modal('<div class="cdrawer-top"><div><b style="font-size:17px">' + K.esc(name(p.employee)) + '</b><br><span class="muted2">Salary structure</span></div><button class="abtn g" data-close type="button">Close</button></div>' +
      '<form class="frm" id="sf"><label>Annual CTC ₹<input name="ctc_annual" type="number" min="0" step="1000" required value="' + (s.ctc_annual || "") + '" placeholder="e.g. 360000"></label>' +
      '<label>Effective from<input name="effective_from" type="date" value="' + ym() + '-01"></label>' +
      '<label>Basic % of CTC<input name="basic_pct" type="number" step="0.5" value="' + (s.basic_pct != null ? s.basic_pct : "") + '" placeholder="default"></label>' +
      '<label>HRA % of basic<input name="hra_pct" type="number" step="0.5" value="' + (s.hra_pct != null ? s.hra_pct : "") + '" placeholder="default"></label>' +
      '<label>Professional tax ₹ a month<input name="pt_monthly" type="number" step="1" value="' + (s.pt_monthly != null ? s.pt_monthly : "") + '" placeholder="default"></label>' +
      '<label>Income tax (TDS) ₹ a month<input name="tds_monthly" type="number" step="1" value="' + (s.tds_monthly || 0) + '"></label>' +
      '<label class="chk"><input type="checkbox" name="pf"' + (s.pf ? " checked" : "") + '> PF</label><label class="chk"><input type="checkbox" name="esi"' + (s.esi ? " checked" : "") + "> ESI (only if gross is within the limit)</label>" +
      '<label class="wide">Note<input name="note" placeholder="e.g. increment April 2027"></label></form><div id="sprev"></div>' +
      '<div class="bar end"><button class="abtn" type="button" id="ssave">Save salary</button></div><p class="msg" id="sfm"></p><div id="shist"></div>', true);
    var f = m.querySelector("#sf");
    function body() {
      function n(k) { return f[k].value === "" ? null : Number(f[k].value); }
      return { employee_id: p.employee.id, ctc_annual: Number(f.ctc_annual.value || 0), basic_pct: n("basic_pct"), hra_pct: n("hra_pct"), pt_monthly: n("pt_monthly"),
               tds_monthly: Number(f.tds_monthly.value || 0), pf: f.pf.checked, esi: f.esi.checked, effective_from: f.effective_from.value, note: f.note.value };
    }
    var tmr = null;
    function prev() { clearTimeout(tmr); tmr = setTimeout(function () { if (!f.ctc_annual.value) return; K.call("POST", "/hrms/salary/preview", body()).then(function (r) { m.querySelector("#sprev").innerHTML = breakup(r); }).catch(function () {}); }, 250); }
    f.oninput = prev; f.onchange = prev; prev();
    m.querySelector("#ssave").onclick = function () {
      K.call("POST", "/hrms/salary", body()).then(function () { m.remove(); after(); }).catch(function (er) { K.say(m.querySelector("#sfm"), false, er.message); });
    };
    K.get("/hrms/salary/" + p.employee.id).then(function (r) {
      if (!r.items.length) return;
      m.querySelector("#shist").innerHTML = '<h4 class="sech">History</h4><div class="tblw"><table class="tbl"><thead><tr><th>From</th><th class="num">Annual CTC</th><th>By</th><th>Note</th></tr></thead><tbody>' +
        r.items.map(function (x) { return "<tr><td>" + dmy(x.effective_from) + '</td><td class="num">' + K.inr(x.ctc_annual) + "</td><td>" + K.esc(x.by_user || "") + "</td><td>" + K.esc(x.note || "") + "</td></tr>"; }).join("") + "</tbody></table></div>";
    });
  }
  function slipEdit(p, after) {
    var s = p.payslip, d = s.data, locked = s.status === "published";
    function lines(obj, key) {
      return Object.keys(obj).map(function (k) { return '<div class="sline"><input data-' + key + '-k value="' + K.esc(k) + '"' + (locked ? " disabled" : "") + '><input type="number" step="0.01" data-' + key + '-v value="' + obj[k] + '"' + (locked ? " disabled" : "") + "></div>"; }).join("") +
        (locked ? "" : '<button class="abtn g sm" type="button" data-add="' + key + '">+ Add line</button>');
    }
    var m = modal('<div class="cdrawer-top"><div><b style="font-size:17px">' + K.esc(name(p.employee)) + '</b><br><span class="muted2">Payslip ' + monthName(s.month) + (locked ? " · published (unpublish to change)" : " · draft") + '</span></div><button class="abtn g" data-close type="button">Close</button></div>' +
      '<div class="kpis">' + K.kpi("Days in month", d.month_days) + K.kpi("Present", fmtNum(d.present)) + K.kpi("Paid leave", fmtNum(d.paid_leave)) + K.kpi("Unpaid leave", fmtNum(d.unpaid_leave)) + K.kpi("Absent", fmtNum(d.absent)) + "</div>" +
      '<div class="bar"><label class="frm-one">Paid days<input id="spd" type="number" step="0.5" min="0" max="' + d.month_days + '" value="' + d.paid_days + '"' + (locked ? " disabled" : "") + "></label>" +
      (locked ? "" : '<button class="abtn g" type="button" id="srecalc">Recalculate from paid days</button>') + "</div>" +
      '<div class="split2"><div><h4 class="sech">Earnings</h4><div id="se">' + lines(d.earnings, "e") + '</div></div><div><h4 class="sech">Deductions</h4><div id="sd">' + lines(d.deductions, "d") + "</div></div></div>" +
      '<label class="frm-one">Note on the payslip<input id="snote" value="' + K.esc(s.note || "") + '"' + (locked ? " disabled" : "") + "></label>" +
      '<div class="bar end">' + (locked ? "" : '<button class="abtn r" type="button" id="sdel">Delete draft</button><button class="abtn" type="button" id="ssv">Save changes</button>') + '</div><p class="msg" id="sem"></p>', true);
    function collect(key) {
      var o = {}, ks = m.querySelectorAll("[data-" + key + "-k]"), vs = m.querySelectorAll("[data-" + key + "-v]");
      for (var i = 0; i < ks.length; i++) if (ks[i].value.trim()) o[ks[i].value.trim()] = Number(vs[i].value || 0);
      return o;
    }
    m.addEventListener("click", function (e) {
      var a = e.target.getAttribute("data-add"); if (!a) return;
      e.target.insertAdjacentHTML("beforebegin", '<div class="sline"><input data-' + a + '-k placeholder="e.g. Bonus"><input type="number" step="0.01" data-' + a + '-v value="0"></div>');
    });
    if (locked) return;
    m.querySelector("#srecalc").onclick = function () {
      K.call("PATCH", "/hrms/payslips/" + s.id, { paid_days: Number(m.querySelector("#spd").value) }).then(function () { m.remove(); after(); }).catch(function (er) { K.say(m.querySelector("#sem"), false, er.message); });
    };
    m.querySelector("#ssv").onclick = function () {
      K.call("PATCH", "/hrms/payslips/" + s.id, { earnings: collect("e"), deductions: collect("d"), note: m.querySelector("#snote").value })
        .then(function () { m.remove(); after(); }).catch(function (er) { K.say(m.querySelector("#sem"), false, er.message); });
    };
    m.querySelector("#sdel").onclick = function () { if (confirm("Delete this draft payslip?")) K.call("DELETE", "/hrms/payslips/" + s.id).then(function () { m.remove(); after(); }); };
  }
  function form16(p) {
    var y = new Date().getFullYear(), m0 = new Date().getMonth();
    var fy = m0 >= 3 ? (y - 1) + "-" + String(y).slice(2) : (y - 2) + "-" + String(y - 1).slice(2);
    var m = modal('<div class="cdrawer-top"><div><b style="font-size:17px">' + K.esc(name(p.employee)) + '</b><br><span class="muted2">Form 16 (PDF from TRACES or your tax consultant)</span></div><button class="abtn g" data-close type="button">Close</button></div>' +
      '<form class="frm" id="ff"><label>Financial year<input name="fy" value="' + fy + '" placeholder="2025-26"></label><label>Part<select name="part">' + opt("AB", "Part A and B", true) + opt("A", "Part A", false) + opt("B", "Part B", false) +
      '</select></label><label class="wide">PDF file<input name="file" type="file" accept="application/pdf"></label></form><div class="bar end"><button class="abtn" type="button" id="fup">Upload</button></div><p class="msg" id="ffm"></p><div id="flist"></div>');
    function list() {
      K.get("/hrms/form16").then(function (r) {
        var mine = r.items.filter(function (x) { return x.employee_id === p.employee.id; });
        m.querySelector("#flist").innerHTML = mine.length ? '<div class="tblw"><table class="tbl"><tbody>' + mine.map(function (x) {
          return "<tr><td>FY " + K.esc(x.fy) + " · Part " + K.esc(x.part) + '</td><td class="acts"><a class="abtn g sm" href="' + K.api + "/hrms/form16/" + x.id + '/file">Open</a> <button class="abtn r sm" type="button" data-fdel="' + x.id + '">Delete</button></td></tr>';
        }).join("") + "</tbody></table></div>" : "";
      });
    }
    list();
    m.addEventListener("click", function (e) { var id = e.target.getAttribute("data-fdel"); if (id && confirm("Delete this Form 16?")) K.call("DELETE", "/hrms/form16/" + id).then(list); });
    m.querySelector("#fup").onclick = function () {
      var f = m.querySelector("#ff"), file = f.file.files[0];
      if (!file) { K.say(m.querySelector("#ffm"), false, "Choose the PDF."); return; }
      put("/hrms/form16/" + p.employee.id + "?fy=" + encodeURIComponent(f.fy.value.trim()) + "&part=" + f.part.value, file)
        .then(function () { K.say(m.querySelector("#ffm"), true, "Uploaded. The employee got a notification."); f.file.value = ""; list(); })
        .catch(function (er) { K.say(m.querySelector("#ffm"), false, er.message); });
    };
  }

  // ================================================================ shared: duration colours, flags, tracker
  function dur(h) {
    h = Number(h || 0);
    if (h < 1) return Math.max(1, Math.round(h * 60)) + "m";
    if (h < 48) return Math.floor(h) + "h " + Math.round((h % 1) * 60) + "m";
    return Math.floor(h / 24) + "d " + Math.floor(h % 24) + "h";
  }
  function slaClass(h) { return h < 4 ? "g" : h < 8 ? "o" : h < 12 ? "b" : "r"; }
  function slaTag(x, done) {
    return '<span class="sla ' + slaClass(x.hours) + '" title="' + (done ? "Took " : "Open for ") + dur(x.hours) + '">' + (done ? "" : "⏱ ") + dur(x.hours) + "</span>" +
      (x.flagged ? ' <span class="flag" title="Over 12 hours">🚩</span>' : "");
  }
  function tracker(items, closedStates, kind) {
    var c = { total: items.length, notseen: 0, flagged: 0, g: 0, o: 0, b: 0, r: 0 };
    var by = {};
    items.forEach(function (x) {
      by[x.status] = (by[x.status] || 0) + 1;
      var done = closedStates.indexOf(x.status) >= 0;
      if (!done && x.assignee_id && !x.seen_at) c.notseen++;
      if (x.flagged) c.flagged++;
      c[slaClass(x.hours)]++;
    });
    var order = kind === "ticket" ? [["open", "Open"], ["in_progress", "Being worked on"], ["waiting", "Waiting for customer"], ["resolved", "Resolved"], ["closed", "Closed"]]
      : [["open", "Open"], ["in_progress", "In progress"], ["done", "Done"], ["cancelled", "Cancelled"]];
    return '<div class="kpis trk">' + order.map(function (o) { return K.kpi(o[1], by[o[0]] || 0); }).join("") +
      K.kpi("Not opened yet", c.notseen, "assigned but the person has not looked at it", c.notseen ? "warn" : "") +
      K.kpi("Flagged", c.flagged, "over 12 hours", c.flagged ? "warn" : "") + "</div>" +
      '<div class="slabar"><span class="sla g">Under 4 h: ' + c.g + '</span><span class="sla o">4–8 h: ' + c.o + '</span><span class="sla b">8–12 h: ' + c.b +
      '</span><span class="sla r">Over 12 h: ' + c.r + '</span><span class="muted2">Time is from creation until done/closed, or until now if still open.</span></div>';
  }
  function seenTag(x, closed) {
    if (closed || !x.assignee_id) return "";
    return x.seen_at ? '<span class="muted2" title="Opened ' + K.esc(K.when(x.seen_at)) + '">👁 seen</span>' : pill("not opened", "warn");
  }
  function peopleOpts(list, sel, blank) {
    return (blank ? '<option value="">' + K.esc(blank) + "</option>" : "") + list.map(function (x) { return opt(x.id, name(x), x.id === sel); }).join("");
  }

  // ================================================================ Tasks
  function tasks(sub) {
    var scope = ["mine", "given", "team", "all", "tracker"].indexOf(sub) >= 0 ? sub : "mine";
    K.loading();
    var canAll = isAdmin() || has("tasks.manage");
    var q = scope === "tracker" ? (canAll ? "all" : "team") : scope;
    K.get("/hrms/tasks?scope=" + q).then(function (d) {
      var people = canAll ? d.everyone : [{ id: K.me.id, name: "Myself" }].concat(d.team);
      var tabs = [["mine", "My tasks"], ["given", "Given by me"]].concat(d.team.length ? [["team", "My team"]] : []).concat(canAll ? [["all", "All tasks"]] : [])
        .concat(canAll || d.team.length ? [["tracker", "Tracker"]] : []);
      var h = top("Tasks", "Your work list. " + (d.team.length || canAll ? "Give tasks to " + (canAll ? "anyone" : "your team") + ", transfer them with a reason, and follow them on the Tracker." : "Mark a task done when you finish it."));
      h += '<div class="seg">' + tabs.map(function (t) { return '<a href="#mytasks/' + t[0] + '" aria-selected="' + (t[0] === scope) + '">' + t[1] + "</a>"; }).join("") + "</div>";
      if (scope === "tracker") h += tracker(d.items, ["done", "cancelled"], "task");
      else h += '<details class="card addcard"><summary><b>+ New task</b></summary><form class="frm" id="tkf"><label class="wide">Task<input name="title" required maxlength="200" placeholder="What needs to be done"></label>' +
        '<label>For<select name="assignee_id">' + people.map(function (x) { return opt(x.id, x.id === K.me.id ? "Myself" : name(x), x.id === K.me.id); }).join("") + "</select></label>" +
        '<label>Due date<input name="due" type="date"></label><label>Priority<select name="priority">' + ["low", "normal", "high", "urgent"].map(function (p) { return opt(p, lbl(p), p === "normal"); }).join("") + "</select></label>" +
        '<label class="wide">Details<textarea name="details" rows="3" maxlength="4000"></textarea></label><button class="abtn" type="submit">Add task</button></form><p class="msg" id="tkm"></p></details>';
      h += '<div class="tblw"><table class="tbl" id="tkt"><thead><tr><th>Task</th><th>For</th><th>From</th><th>Due</th><th>Priority</th><th>Status</th><th>Time</th></tr></thead><tbody>';
      if (!d.items.length) h += '<tr><td colspan="7" class="empty">No tasks here.</td></tr>';
      var today = ymd();
      d.items.forEach(function (t) {
        var done = t.status === "done" || t.status === "cancelled";
        var late = t.due && t.due < today && !done;
        h += '<tr class="click' + (t.flagged ? " flagrow" : "") + '" data-t="' + t.id + '"><td><b>' + K.esc(t.title) + "</b>" + (t.transfers ? ' <span class="muted2">↪ ' + t.transfers + "×</span>" : "") +
          "</td><td>" + K.esc(t.assignee) + "<br>" + seenTag(t, done) + "</td><td>" + K.esc(t.creator) + '</td><td class="nowrap">' + (t.due ? dmy(t.due) + (late ? " " + pill("late", "bad") : "") : "—") +
          "</td><td>" + pill(lbl(t.priority), PRI[t.priority]) + "</td><td>" + pill(lbl(t.status), TST[t.status]) + '</td><td class="nowrap">' + slaTag(t, done) + "</td></tr>";
      });
      K.main.innerHTML = h + "</tbody></table></div>";
      if ($("tkf")) $("tkf").onsubmit = function (e) {
        e.preventDefault();
        var f = this;
        K.call("POST", "/hrms/tasks", { title: f.title.value, details: f.details.value, assignee_id: Number(f.assignee_id.value), due: f.due.value, priority: f.priority.value })
          .then(function () { tasks(scope); }).catch(function (er) { K.say($("tkm"), false, er.message); });
      };
      $("tkt").onclick = function (e) { var tr = e.target.closest("tr[data-t]"); if (tr) taskOpen(Number(tr.getAttribute("data-t")), function () { tasks(scope); }, people); };
    }).catch(K.fail);
  }
  function taskOpen(id, after, people) {
    K.get("/hrms/tasks/" + id).then(function (d) {
      var t = d.task, boss = t.created_by_id === K.me.id || isAdmin() || has("tasks.manage") || (people || []).some(function (p) { return p.id === t.assignee_id && p.id !== K.me.id; });
      var owner = !!(K.hr && K.hr.is_owner), done = t.status === "done" || t.status === "cancelled";
      people = people || [];
      var m = modal('<div class="cdrawer-top"><div><b style="font-size:17px">' + K.esc(t.title) + '</b><br><span class="muted2">For ' + K.esc(t.assignee) + " · from " + K.esc(t.creator) + (t.due ? " · due " + dmy(t.due) : "") +
        (t.transfers ? " · transferred " + t.transfers + "×" : "") + "</span></div>" + '<button class="abtn g" data-close type="button">Close</button></div>' + (t.details ? '<div class="card"><div class="assign">' + K.esc(t.details) + "</div></div>" : "") +
        '<div class="bar">' + pill(lbl(t.status), TST[t.status]) + pill(lbl(t.priority), PRI[t.priority]) + slaTag(t, done) + seenTag(t, done) +
        (t.flagged && owner ? '<button class="abtn g sm" type="button" data-unflag>Remove flag</button>' : "") + "</div>" +
        (boss ? '<details class="card more"><summary>Edit or transfer</summary><form class="frm" id="tef"><label class="wide">Task<input name="title" value="' + K.esc(t.title) + '"></label>' +
          '<label>Due date<input name="due" type="date" value="' + K.esc(t.due || "") + '"></label><label>Priority<select name="priority">' + ["low", "normal", "high", "urgent"].map(function (p) { return opt(p, lbl(p), p === t.priority); }).join("") + "</select></label>" +
          '<label class="wide">Details<textarea name="details" rows="3">' + K.esc(t.details || "") + "</textarea></label>" +
          (people.length ? '<label>Transfer to<select name="assignee_id">' + peopleOpts(people.filter(function (p) { return p.id !== t.assignee_id; }), null, "Keep with " + t.assignee) + "</select></label>" +
            '<label class="wide">Reason for the transfer' + (owner ? " (optional for you)" : " (required)") + '<input name="reason" maxlength="500" placeholder="e.g. on leave this week, needs billing access"></label>' : "") +
          '</form><div class="bar end"><button class="abtn" type="button" id="tesv">Save changes</button></div></details>' : "") +
        '<div class="chatlog">' + d.notes.map(function (n) { return '<div class="bub ' + (/^Transferred/.test(n.text) ? "you" : "agile") + '">' + K.esc(n.text) + "<small>" + K.esc(n.by_name) + " · " + K.when(n.at) + "</small></div>"; }).join("") + "</div>" +
        '<textarea id="tcm" rows="2" placeholder="Add an update or comment" class="tarea"></textarea>' +
        '<div class="bar end" style="margin-top:8px">' + (boss ? '<button class="abtn r sm" type="button" data-del>Delete</button>' : "") + (boss && t.status !== "cancelled" ? '<button class="abtn g sm" type="button" data-st="cancelled">Cancel task</button>' : "") +
        '<button class="abtn g sm" type="button" data-st="">Add comment</button>' + (t.status !== "in_progress" && t.status !== "done" ? '<button class="abtn g sm" type="button" data-st="in_progress">Start</button>' : "") +
        (t.status !== "done" ? '<button class="abtn sm" type="button" data-st="done">Mark done</button>' : '<button class="abtn g sm" type="button" data-st="open">Reopen</button>') + '</div><p class="msg" id="tom"></p>', true);
      function reopen() { m.remove(); after(); taskOpen(id, after, people); }
      if (m.querySelector("#tesv")) m.querySelector("#tesv").onclick = function () {
        var f = m.querySelector("#tef"), b = { title: f.title.value, details: f.details.value, due: f.due.value || null, priority: f.priority.value };
        if (!b.due) delete b.due;
        if (f.assignee_id && f.assignee_id.value) { b.assignee_id = Number(f.assignee_id.value); b.reason = f.reason.value; }
        K.call("PATCH", "/hrms/tasks/" + id, b).then(reopen).catch(function (er) { K.say(m.querySelector("#tom"), false, er.message); });
      };
      m.addEventListener("click", function (e) {
        if (e.target.hasAttribute("data-unflag")) { K.call("POST", "/hrms/tasks/" + id + "/unflag").then(reopen); return; }
        if (e.target.hasAttribute("data-del")) { if (confirm("Delete this task?")) K.call("DELETE", "/hrms/tasks/" + id).then(function () { m.remove(); after(); }); return; }
        var st = e.target.getAttribute("data-st"); if (st === null) return;
        var body = { comment: m.querySelector("#tcm").value };
        if (st) body.status = st;
        if (!st && !body.comment.trim()) { K.say(m.querySelector("#tom"), false, "Write a comment first."); return; }
        K.call("PATCH", "/hrms/tasks/" + id, body).then(reopen).catch(function (er) { K.say(m.querySelector("#tom"), false, er.message); });
      });
    }).catch(function (e) { alert(e.message); });
  }

  // ================================================================ Tickets
  function tickets(sub) {
    var scope = ["mine", "raised", "queue", "all", "tracker"].indexOf(sub) >= 0 ? sub : "mine";
    K.loading();
    var q = scope === "tracker" ? "all" : scope;
    K.get("/hrms/tickets?scope=" + q).then(function (d) {
      if (scope === "tracker" && !d.manage) { location.hash = "tickets/mine"; return; }
      var tabs = [["mine", "Assigned to me"], ["raised", "Raised by me"]].concat(d.manage ? [["queue", "Not assigned (" + (d.counts.queue || 0) + ")"], ["all", "All tickets"], ["tracker", "Tracker"]] : []);
      var h = top("Support tickets", "Customer and internal issues. Work on the tickets assigned to you and close them with the fix. A ticket can be transferred with a reason.");
      h += '<div class="seg">' + tabs.map(function (t) { return '<a href="#tickets/' + t[0] + '" aria-selected="' + (t[0] === scope) + '">' + K.esc(t[1]) + "</a>"; }).join("") + "</div>";
      if (scope === "tracker") h += tracker(d.items, ["resolved", "closed"], "ticket");
      else h += '<details class="card addcard"><summary><b>+ New ticket</b></summary><form class="frm" id="nkf"><label class="wide">Subject<input name="subject" required maxlength="200" placeholder="e.g. IVR not answering for XYZ Finance"></label>' +
        '<label>Customer<input name="customer" maxlength="160"></label><label>Contact (phone / email)<input name="contact" maxlength="160"></label>' +
        '<label>Category<select name="category">' + CATS.map(function (c) { return opt(c, c, false); }).join("") + "</select></label>" +
        '<label>Priority<select name="priority">' + ["low", "normal", "high", "urgent"].map(function (p) { return opt(p, lbl(p), p === "normal"); }).join("") + "</select></label>" +
        (d.manage ? '<label>Assign to<select name="assignee_id">' + peopleOpts(d.people, null, "Not yet") + "</select></label>" : "") +
        '<label class="wide">Details<textarea name="details" rows="4" maxlength="6000"></textarea></label><button class="abtn" type="submit">Create ticket</button></form><p class="msg" id="nkm"></p></details>';
      h += '<div class="tblw"><table class="tbl" id="tkl"><thead><tr><th>Ticket</th><th>Subject</th><th>Customer</th><th>Assigned to</th><th>Priority</th><th>Status</th><th>Time</th></tr></thead><tbody>';
      if (!d.items.length) h += '<tr><td colspan="7" class="empty">No tickets here.</td></tr>';
      d.items.forEach(function (t) {
        var done = t.status === "resolved" || t.status === "closed";
        h += '<tr class="click' + (t.flagged ? " flagrow" : "") + '" data-k="' + t.id + '"><td class="nowrap"><b>' + K.esc(t.number) + "</b>" + (t.transfers ? '<br><span class="muted2">↪ ' + t.transfers + "×</span>" : "") +
          "</td><td>" + K.esc(t.subject) + (t.category ? '<br><span class="muted2">' + K.esc(t.category) + "</span>" : "") + "</td><td>" + K.esc(t.customer || "") +
          "</td><td>" + (t.assignee ? K.esc(t.assignee || t.assignee_username) + "<br>" + seenTag(t, done) : '<span class="muted2">—</span>') + "</td><td>" + pill(lbl(t.priority), PRI[t.priority]) + "</td><td>" + pill(lbl(t.status), TST[t.status]) +
          '</td><td class="nowrap">' + slaTag(t, done) + "</td></tr>";
      });
      K.main.innerHTML = h + "</tbody></table></div>";
      if ($("nkf")) $("nkf").onsubmit = function (e) {
        e.preventDefault();
        var f = this, b = { subject: f.subject.value, customer: f.customer.value, contact: f.contact.value, category: f.category.value, priority: f.priority.value, details: f.details.value };
        if (f.assignee_id && f.assignee_id.value) b.assignee_id = Number(f.assignee_id.value);
        K.call("POST", "/hrms/tickets", b).then(function (r) { K.say($("nkm"), true, "Created " + r.number + "."); setTimeout(function () { tickets(scope); }, 700); }).catch(function (er) { K.say($("nkm"), false, er.message); });
      };
      $("tkl").onclick = function (e) { var tr = e.target.closest("tr[data-k]"); if (tr) ticketOpen(Number(tr.getAttribute("data-k")), d, function () { tickets(scope); }); };
    }).catch(K.fail);
  }
  var CATS = ["IVR", "Dialer / webco", "OBD / voice broadcast", "SMS / WhatsApp", "Website", "Billing", "Internal IT", "Other"];
  function ticketOpen(id, list, after) {
    K.get("/hrms/tickets/" + id).then(function (d) {
      var t = d.ticket, man = list.manage, done = t.status === "resolved" || t.status === "closed";
      var m = modal('<div class="cdrawer-top"><div><b style="font-size:17px">' + K.esc(t.number) + " · " + K.esc(t.subject) + '</b><br><span class="muted2">' + K.esc(t.customer || "") + (t.contact ? " · " + K.esc(t.contact) : "") +
        " · raised by " + K.esc(t.creator || "") + " · " + K.when(t.created_at) + (t.transfers ? " · transferred " + t.transfers + "×" : "") + '</span></div><button class="abtn g" data-close type="button">Close</button></div>' +
        (t.details ? '<div class="card"><div class="assign">' + K.esc(t.details) + "</div></div>" : "") +
        '<div class="bar">' + pill(lbl(t.status), TST[t.status]) + pill(lbl(t.priority), PRI[t.priority]) + (t.assignee ? pill("Assigned: " + t.assignee) : pill("Not assigned", "warn")) + slaTag(t, done) + seenTag(t, done) +
        (t.flagged && d.owner ? '<button class="abtn g sm" type="button" data-unflag>Remove flag</button>' : "") +
        (man ? '<select id="kpr">' + ["low", "normal", "high", "urgent"].map(function (p) { return opt(p, lbl(p), p === t.priority); }).join("") + "</select>" : "") + "</div>" +
        (d.can_transfer ? '<details class="card more"' + (!t.assignee_id && man ? " open" : "") + "><summary>" + (t.assignee_id ? "Transfer this ticket" : "Assign this ticket") + '</summary><form class="frm" id="ktf"><label>' + (t.assignee_id ? "Transfer to" : "Assign to") +
          '<select name="assignee_id">' + peopleOpts(list.people.filter(function (p) { return p.id !== t.assignee_id; }), null, "Choose…") + "</select></label>" +
          (t.assignee_id ? '<label class="wide">Reason' + (d.owner ? " (optional for you)" : " (required)") + '<input name="reason" maxlength="500" placeholder="e.g. needs a SIP engineer"></label>' : "") +
          '</form><div class="bar end"><button class="abtn" type="button" id="ktsv">' + (t.assignee_id ? "Transfer" : "Assign") + "</button></div></details>" : "") +
        (d.can_edit ? '<details class="card more"><summary>Edit ticket</summary><form class="frm" id="kef"><label class="wide">Subject<input name="subject" value="' + K.esc(t.subject) + '"></label>' +
          '<label>Customer<input name="customer" value="' + K.esc(t.customer || "") + '"></label><label>Contact<input name="contact" value="' + K.esc(t.contact || "") + '"></label>' +
          '<label>Category<select name="category">' + CATS.map(function (c) { return opt(c, c, c === t.category); }).join("") + '</select></label><label class="wide">Details<textarea name="details" rows="3">' + K.esc(t.details || "") + "</textarea></label>" +
          '</form><div class="bar end"><button class="abtn" type="button" id="kesv">Save</button></div></details>' : "") +
        '<div class="chatlog">' + d.notes.map(function (n) { return '<div class="bub ' + (n.internal || /^Transferred/.test(n.text) ? "you" : "agile") + '">' + K.esc(n.text) + "<small>" + K.esc(n.by_name) + " · " + K.when(n.at) + (n.internal ? " · internal" : "") + "</small></div>"; }).join("") + "</div>" +
        '<textarea id="kcm" rows="3" placeholder="Update, reply or the fix" class="tarea"></textarea>' +
        '<label class="chk" style="margin-top:6px"><input type="checkbox" id="kint"> Internal note (team only)</label>' +
        '<div class="bar end" style="margin-top:8px">' + (man ? '<button class="abtn r sm" type="button" data-kdel>Delete</button>' : "") + '<button class="abtn g sm" type="button" data-ks="">Add update</button>' +
        (t.status === "open" ? '<button class="abtn g sm" type="button" data-ks="in_progress">Start work</button>' : "") + (t.status !== "waiting" && !done ? '<button class="abtn g sm" type="button" data-ks="waiting">Waiting for customer</button>' : "") +
        (!done ? '<button class="abtn sm" type="button" data-ks="resolved">Resolved</button>' : '<button class="abtn g sm" type="button" data-ks="open">Reopen</button>') +
        (t.status === "resolved" ? '<button class="abtn sm" type="button" data-ks="closed">Close ticket</button>' : "") + '</div><p class="msg" id="kom"></p>', true);
      function patch(b) { K.call("PATCH", "/hrms/tickets/" + id, b).then(function () { m.remove(); after(); ticketOpen(id, list, after); }).catch(function (er) { K.say(m.querySelector("#kom"), false, er.message); }); }
      if (man) m.querySelector("#kpr").onchange = function () { patch({ priority: this.value }); };
      if (m.querySelector("#ktsv")) m.querySelector("#ktsv").onclick = function () {
        var f = m.querySelector("#ktf"); if (!f.assignee_id.value) { K.say(m.querySelector("#kom"), false, "Choose the person."); return; }
        patch({ assignee_id: Number(f.assignee_id.value), reason: f.reason ? f.reason.value : "" });
      };
      if (m.querySelector("#kesv")) m.querySelector("#kesv").onclick = function () {
        var f = m.querySelector("#kef"); patch({ subject: f.subject.value, customer: f.customer.value, contact: f.contact.value, category: f.category.value, details: f.details.value });
      };
      m.addEventListener("click", function (e) {
        if (e.target.hasAttribute("data-unflag")) { K.call("POST", "/hrms/tickets/" + id + "/unflag").then(function () { m.remove(); after(); ticketOpen(id, list, after); }); return; }
        if (e.target.hasAttribute("data-kdel")) { if (confirm("Delete this ticket?")) K.call("DELETE", "/hrms/tickets/" + id).then(function () { m.remove(); after(); }); return; }
        var st = e.target.getAttribute("data-ks"); if (st === null) return;
        var b = { comment: m.querySelector("#kcm").value, internal: m.querySelector("#kint").checked };
        if (st) b.status = st;
        if (!st && !b.comment.trim()) { K.say(m.querySelector("#kom"), false, "Write the update first."); return; }
        patch(b);
      });
    }).catch(function (e) { alert(e.message); });
  }

  // ================================================================ Policies
  function policies() {
    K.loading();
    K.get("/hrms/policies").then(function (d) {
      var h = top("Policies", "Company, HR, POSH and compliance policies. Read each one and press “I have read and accept”." + (d.manage ? " You can add and change policies; a changed policy asks everyone to accept again." : ""),
        d.manage ? '<button class="abtn" type="button" id="pnew">+ New policy</button>' : "");
      if (d.pending) h += '<p class="note">' + d.pending + " polic" + (d.pending === 1 ? "y is" : "ies are") + " waiting for you to read and accept.</p>";
      var cats = {};
      d.items.forEach(function (p) { (cats[p.category || "Company"] = cats[p.category || "Company"] || []).push(p); });
      if (!d.items.length) h += '<div class="card"><p class="empty">No policies yet.</p></div>';
      Object.keys(cats).forEach(function (c) {
        h += '<h3 class="sech">' + K.esc(c) + '</h3><div class="pols">' + cats[c].map(function (p) {
          return '<button type="button" class="card pol" data-p="' + p.id + '"><b>' + K.esc(p.title) + "</b><span>" + (p.published ? "" : pill("Draft", "off") + " ") + (p.ack_required ? (p.acked ? pill("Accepted", "good") : pill("Please read", "warn")) : "") +
            (d.manage ? ' <span class="muted2">' + (p.acks || 0) + " / " + (p.staff || 0) + " accepted</span>" : "") + '</span><small class="muted2">Version ' + p.version + " · " + K.when(p.updated_at) + "</small></button>";
        }).join("") + "</div>";
      });
      K.main.innerHTML = h;
      if ($("pnew")) $("pnew").onclick = function () { policyEdit(null); };
      K.main.onclick = function (e) { var b = e.target.closest("[data-p]"); if (b) policyOpen(d.items.filter(function (x) { return x.id === Number(b.getAttribute("data-p")); })[0], d.manage); };
    }).catch(K.fail);
  }
  function policyOpen(p, manage) {
    var body = K.esc(p.body || "").split(/\n{2,}/).map(function (x) { return "<p>" + x.replace(/\n/g, "<br>") + "</p>"; }).join("");
    var m = modal('<div class="cdrawer-top"><div><b style="font-size:18px">' + K.esc(p.title) + '</b><br><span class="muted2">' + K.esc(p.category || "") + " · version " + p.version + '</span></div><button class="abtn g" data-close type="button">Close</button></div>' +
      '<div class="card polbody">' + (body || '<p class="muted2">See the attached PDF.</p>') + (p.file ? '<p><a class="abtn g sm" target="_blank" rel="noopener" href="' + K.api + "/hrms/policies/" + p.id + '/file">Open the PDF</a></p>' : "") + "</div>" +
      '<div class="bar end">' + (manage ? '<button class="abtn g sm" type="button" data-pe>Edit</button><button class="abtn g sm" type="button" data-pa>Who accepted</button><button class="abtn r sm" type="button" data-pd>Delete</button>' : "") +
      (p.ack_required && p.published ? (p.acked ? pill("You accepted this version", "good") : '<button class="abtn" type="button" data-ack>I have read and accept</button>') : "") + '</div><p class="msg" id="pom"></p><div id="pack"></div>', true);
    m.addEventListener("click", function (e) {
      if (e.target.hasAttribute("data-ack")) K.call("POST", "/hrms/policies/" + p.id + "/ack").then(function () { m.remove(); policies(); });
      if (e.target.hasAttribute("data-pe")) { m.remove(); policyEdit(p); }
      if (e.target.hasAttribute("data-pd") && confirm("Delete this policy?")) K.call("DELETE", "/hrms/policies/" + p.id).then(function () { m.remove(); policies(); });
      if (e.target.hasAttribute("data-pa")) K.get("/hrms/policies/" + p.id + "/acks").then(function (r) {
        m.querySelector("#pack").innerHTML = '<div class="tblw"><table class="tbl"><tbody>' + r.items.map(function (x) { return "<tr><td>" + K.esc(name(x)) + "</td><td>" + (x.at ? pill("Accepted " + K.when(x.at), "good") : pill("Not yet", "warn")) + "</td></tr>"; }).join("") + "</tbody></table></div>";
      });
    });
  }
  function policyEdit(p) {
    p = p || { title: "", category: "Company", body: "", ack_required: 1, published: 1 };
    var m = modal('<div class="cdrawer-top"><b style="font-size:17px">' + (p.id ? "Edit policy" : "New policy") + '</b><button class="abtn g" data-close type="button">Close</button></div>' +
      '<form class="frm" id="pf"><label class="wide">Title<input name="title" required value="' + K.esc(p.title) + '" placeholder="e.g. Prevention of Sexual Harassment (POSH) Policy"></label>' +
      '<label>Category<select name="category">' + ["Company", "HR", "POSH", "Compliance", "IT & security", "Leave", "Code of conduct"].map(function (c) { return opt(c, c, c === p.category); }).join("") + "</select></label>" +
      '<label class="chk"><input type="checkbox" name="ack_required"' + (p.ack_required ? " checked" : "") + '> Everyone must accept</label><label class="chk"><input type="checkbox" name="published"' + (p.published ? " checked" : "") + "> Published</label>" +
      '<label class="wide">Text (blank line = new paragraph)<textarea name="body" rows="14">' + K.esc(p.body || "") + '</textarea></label><label class="wide">Attach a PDF (optional)<input name="file" type="file" accept="application/pdf"></label></form>' +
      '<div class="bar end"><button class="abtn" type="button" id="psv">Save</button></div><p class="msg" id="pfm"></p>', true);
    m.querySelector("#psv").onclick = function () {
      var f = m.querySelector("#pf"), b = { title: f.title.value, category: f.category.value, body: f.body.value, ack_required: f.ack_required.checked, published: f.published.checked };
      (p.id ? K.call("PATCH", "/hrms/policies/" + p.id, b).then(function () { return { id: p.id }; }) : K.call("POST", "/hrms/policies", b)).then(function (r) {
        var file = f.file.files[0];
        return file ? put("/hrms/policies/" + r.id + "/file", file) : null;
      }).then(function () { m.remove(); policies(); }).catch(function (er) { K.say(m.querySelector("#pfm"), false, er.message); });
    };
  }

  // ================================================================ ID card, photo, My team
  function initials(n) { return String(n || "?").trim().split(/\s+/).slice(0, 2).map(function (w) { return w.charAt(0).toUpperCase(); }).join(""); }
  function avatar(id, photo, nm, cls) {
    return photo ? '<img class="av ' + (cls || "") + '" alt="" src="' + K.api + "/hrms/photo/" + id + "?v=" + encodeURIComponent(photo) + '">'
      : '<span class="av ini ' + (cls || "") + '">' + K.esc(initials(nm)) + "</span>";
  }
  window.ATE_AVATAR = function (kit, id, photo, nm, cls) { K = K || kit; return avatar(id, photo, nm, cls); };
  // Photo panel on the profile (upload/change/remove photo) + "Generate ID card".
  // The ID card itself is drawn on the server in the company design (front + back), so the screen, the PNG and the print all match.
  function photoPanel(emp, p, edit, cardOk) {
    p = p || {};
    var ph = p.photo ? '<img alt="" src="' + K.api + "/hrms/photo/" + emp.id + "?v=" + encodeURIComponent(p.photo) + '">' : '<span class="phc-ini">' + K.esc(initials(name(emp))) + "</span>";
    return '<div class="phc"><div class="phc-ph">' + ph + '</div><div class="phc-i"><b>' + K.esc(name(emp)) + "</b>" +
      (emp.designation ? "<span>" + K.esc(emp.designation) + "</span>" : "") + (p.emp_code ? '<span class="phc-code">' + K.esc(p.emp_code) + "</span>" : "") +
      (edit ? '<div class="phc-t"><label class="idc-chg"><input type="file" accept="image/jpeg,image/png,image/webp" id="phfile" class="sr-file">📷 ' + (p.photo ? "Change photo" : "Upload photo") + "</label>" +
        (p.photo ? '<button class="abtn g sm" type="button" id="phdel">Remove photo</button>' : "") + "</div>" : "") +
      (cardOk ? '<div class="phc-t"><button class="abtn" type="button" id="genid">🪪 Generate ID card</button>' + (edit ? '<a class="abtn g sm" href="#" id="toDetails">✎ Edit details</a>' : "") + "</div>" : "") +
      (edit ? '<p class="muted2 phc-h">The photo is used on the ID card. Use a clear, front-facing photo (JPG or PNG, up to 5 MB).</p>' : "") + "</div></div>";
  }
  function idCardModal(emp) {
    var base = K.api + "/hrms/idcard/" + emp.id + "/", t = "?t=" + Date.now();
    var m = modal('<div class="ah"><h3>ID card · ' + K.esc(name(emp)) + '</h3><button class="abtn g sm" type="button" data-close>Close</button></div>' +
      '<div class="idgen"><figure class="ld"><img alt="ID card front" src="' + base + "front.png" + t + '"><figcaption>Front</figcaption></figure>' +
      '<figure class="ld"><img alt="ID card back" src="' + base + "back.png" + t + '"><figcaption>Back</figcaption></figure></div>' +
      '<div class="bar end idgen-b"><a class="abtn g" href="' + base + "front.png" + t + '&download=1">Download front (PNG)</a><a class="abtn g" href="' + base + "back.png" + t + '&download=1">Download back (PNG)</a>' +
      '<a class="abtn g" href="' + base + "card.pdf" + t + '&download=1">Download PDF</a><a class="abtn" target="_blank" rel="noopener" href="' + base + "card.pdf" + t + '">🖨 Print</a></div>' +
      '<p class="muted2">Card size 54 × 86 mm (standard PVC card). The PDF has both sides at real size, with cut marks; print at 100%.</p>', true);
    m.querySelectorAll(".idgen img").forEach(function (im) {
      if (im.complete && im.naturalWidth) im.parentNode.classList.remove("ld");
      im.onload = function () { im.parentNode.classList.remove("ld"); };
      im.onerror = function () { im.parentNode.innerHTML = '<p class="msg bad">Could not make the card. Try again.</p>'; };
    });
  }
  function bindPhoto(empId, after) {
    var d = $("phdel");
    if (d) d.onclick = function () { if (confirm("Remove this photo?")) K.call("DELETE", "/hrms/photo/" + empId).then(after).catch(function (er) { alert(er.message); }); };
    var f = $("phfile"); if (!f) return;
    f.onchange = function () {
      var file = f.files[0]; if (!file) return;
      if (file.size > 5 * 1024 * 1024) { alert("Photo is larger than 5 MB."); return; }
      put("/hrms/photo/" + empId, file).then(after).catch(function (er) { alert(er.message); });
    };
  }
  window.ATE_PHOTO_UP = function (kit, empId, file) { K = K || kit; return put("/hrms/photo/" + empId, file); };

  var MS = { present: ["In", "good"], half_day: ["Half day", "warn"], absent: ["Not in", "bad"], not_yet: ["Not in yet", "off"], leave: ["On leave", "voice"], off: ["Off today", "off"] };
  function memberTile(c) {
    var e = c.employee, p = c.profile, st = MS[c.status] || [c.status, ""];
    return '<a class="mtile" href="#myteam/' + e.id + '">' + avatar(e.id, p.photo, name(e), "lg") + '<div class="mt-i"><b>' + K.esc(name(e)) + "</b><span>" + K.esc(e.designation || "") +
      (p.emp_code ? " · " + K.esc(p.emp_code) : "") + '</span><div class="mt-p">' + pill(st[0] + (c.today && c.today.check_in ? " " + c.today.check_in : "") + (c.leave_today ? " (" + c.leave_today + ")" : ""), st[1]) +
      (c.open_tasks ? pill(c.open_tasks + " task" + (c.open_tasks === 1 ? "" : "s") + (c.late_tasks ? ", " + c.late_tasks + " late" : ""), c.late_tasks ? "bad" : "") : "") +
      (c.pending_leave ? pill(c.pending_leave + " leave to approve", "warn") : "") + (c.team_size ? pill("team of " + c.team_size, "off") : "") + "</div></div></a>";
  }
  function myTeam(sub) {
    if (/^\d+$/.test(sub)) return member(Number(sub));
    K.loading();
    K.get("/hrms/team").then(function (d) {
      var h = top("My team", "The people who report to you, with today's attendance, their tasks and leave. Open a person for full details.");
      if (d.manager) h += '<h3 class="sech">You report to</h3><div class="mgrid one">' + memberTile(d.manager).replace('href="#myteam/' + d.manager.employee.id + '"', 'href="#myteam" onclick="return false"') + "</div>";
      h += '<h3 class="sech">Reporting to you (' + d.direct.length + ")</h3>";
      h += d.direct.length ? '<div class="mgrid">' + d.direct.map(memberTile).join("") + "</div>" :
        '<div class="card"><p class="empty">Nobody reports to you yet. The admin sets "Reports to" in Users &amp; rights.</p></div>';
      if (d.below.length) h += '<h3 class="sech">In their teams (' + d.below.length + ')</h3><div class="mgrid">' + d.below.map(memberTile).join("") + "</div>";
      K.main.innerHTML = h;
    }).catch(K.fail);
  }
  function member(id, month, tab) {
    month = month || ym(); tab = tab || "att";
    K.loading();
    K.get("/hrms/team/" + id + "?month=" + month).then(function (d) {
      var c = d.card, e = c.employee, s = d.summary;
      var h = top(K.esc(name(e)), K.esc(e.designation || ""), '<a class="abtn g" href="#myteam">← My team</a>');
      h += '<div class="mhead">' + '<div class="card">' + photoPanel(e, c.profile, false, false) + "</div>" + '<div class="mside"><div class="card"><h3>Today</h3>' +
        pill((MS[c.status] || [c.status])[0], (MS[c.status] || [0, ""])[1]) + (c.today ? '<p class="muted2">In ' + K.esc(c.today.check_in || "—") + " · Out " + K.esc(c.today.check_out || "—") + "<br>" + where(c.today, "in") + "</p>" : "") + "</div>" +
        '<div class="card"><h3>Contact</h3><p class="muted2">' + (d.contact.address ? K.esc(d.contact.address) + "<br>" : "") + (d.contact.emergency ? "Emergency: " + K.esc(d.contact.emergency) : "") +
        (!d.contact.address && !d.contact.emergency ? "Not filled yet." : "") + "</p></div>" +
        '<div class="card"><h3>Leave left (' + new Date().getFullYear() + ')</h3><div class="minibal">' + d.balances.filter(function (b) { return b.active && b.paid; }).map(function (b) { return "<span><b>" + fmtNum(b.left) + "</b> " + K.esc(b.code) + "</span>"; }).join("") + "</div></div></div></div>";
      var tabs = [["att", "Attendance"], ["tasks", "Tasks (" + d.tasks.filter(function (t) { return t.status === "open" || t.status === "in_progress"; }).length + " open)"], ["leave", "Leave"]].concat(d.team.length ? [["team", "Their team (" + d.team.length + ")"]] : []);
      h += '<div class="seg">' + tabs.map(function (t) { return '<a href="#" data-mt="' + t[0] + '" aria-selected="' + (t[0] === tab) + '">' + K.esc(t[1]) + "</a>"; }).join("") + "</div>";
      if (tab === "att") {
        h += '<div class="bar"><input type="month" id="mm" value="' + month + '"></div><div class="kpis">' + K.kpi("Working days", fmtNum(s.working_days)) + K.kpi("Present", fmtNum(s.present), "", "good") +
          K.kpi("Paid leave", fmtNum(s.paid_leave)) + K.kpi("Unpaid leave", fmtNum(s.unpaid_leave)) + K.kpi("Absent", fmtNum(s.absent), "", s.absent ? "warn" : "") + "</div>" +
          '<div class="tblw"><table class="tbl"><thead><tr><th>Date</th><th>In</th><th>Out</th><th class="num">Hours</th><th>Status</th><th>Where</th></tr></thead><tbody>' +
          (d.attendance.length ? d.attendance.slice().reverse().map(function (a) { var stv = ST[a.day_status] || [a.day_status, ""];
            return "<tr><td>" + dmy(a.day) + "</td><td>" + K.esc(a.check_in || "—") + (a.late ? " " + pill("late", "warn") : "") + "</td><td>" + K.esc(a.check_out || "—") + '</td><td class="num">' + (a.hours != null ? a.hours : "—") +
              "</td><td>" + pill(stv[0], stv[1]) + "</td><td>" + where(a, "in") + "</td></tr>"; }).join("") : '<tr><td colspan="6" class="empty">No entries this month.</td></tr>') + "</tbody></table></div>";
      }
      if (tab === "tasks") {
        if (d.can_give_task) h += '<div class="card"><h3>Give a task to ' + K.esc(name(e)) + '</h3><form class="frm" id="gtf"><label class="wide">Task<input name="title" required maxlength="200"></label>' +
          '<label>Due date<input name="due" type="date"></label><label>Priority<select name="priority">' + ["low", "normal", "high", "urgent"].map(function (p) { return opt(p, lbl(p), p === "normal"); }).join("") + "</select></label>" +
          '<label class="wide">Details<textarea name="details" rows="2"></textarea></label><button class="abtn" type="submit">Give task</button></form><p class="msg" id="gtm"></p></div>';
        h += '<div class="tblw"><table class="tbl" id="mtk"><thead><tr><th>Task</th><th>From</th><th>Due</th><th>Priority</th><th>Status</th></tr></thead><tbody>' +
          (d.tasks.length ? d.tasks.map(function (t) { return '<tr class="click" data-t="' + t.id + '"><td><b>' + K.esc(t.title) + "</b></td><td>" + K.esc(t.creator) + "</td><td>" + (t.due ? dmy(t.due) : "—") + "</td><td>" + pill(lbl(t.priority), PRI[t.priority]) + "</td><td>" + pill(lbl(t.status), TST[t.status]) + "</td></tr>"; }).join("")
            : '<tr><td colspan="5" class="empty">No tasks.</td></tr>') + "</tbody></table></div>";
      }
      if (tab === "leave") {
        h += '<div class="tblw"><table class="tbl"><thead><tr><th>Dates</th><th>Type</th><th class="num">Days</th><th>Reason</th><th>Status</th></tr></thead><tbody>' +
          (d.leaves.length ? d.leaves.map(function (l) { return "<tr><td>" + dmy(l.start) + (l.end !== l.start ? " – " + dmy(l.end) : "") + "</td><td>" + K.esc(l.code) + '</td><td class="num">' + fmtNum(l.days) + "</td><td>" + K.esc(l.reason || "") + "</td><td>" + pill(lbl(l.status), LST[l.status]) + "</td></tr>"; }).join("")
            : '<tr><td colspan="5" class="empty">No leave yet.</td></tr>') + "</tbody></table></div>" + (c.pending_leave ? '<p><a class="abtn" href="#approvals">Go to approvals</a></p>' : "");
      }
      if (tab === "team") h += '<div class="mgrid">' + d.team.map(memberTile).join("") + "</div>";
      K.main.innerHTML = h;
      K.main.querySelectorAll("[data-mt]").forEach(function (a) { a.onclick = function (ev) { ev.preventDefault(); member(id, month, a.getAttribute("data-mt")); }; });
      if ($("mm")) $("mm").onchange = function () { member(id, this.value, "att"); };
      if ($("gtf")) $("gtf").onsubmit = function (ev) {
        ev.preventDefault(); var f = this;
        K.call("POST", "/hrms/tasks", { title: f.title.value, details: f.details.value, assignee_id: id, due: f.due.value, priority: f.priority.value })
          .then(function () { member(id, month, "tasks"); }).catch(function (er) { K.say($("gtm"), false, er.message); });
      };
      if ($("mtk")) $("mtk").onclick = function (ev) { var tr = ev.target.closest("tr[data-t]"); if (tr) taskOpen(Number(tr.getAttribute("data-t")), function () { member(id, month, "tasks"); }); };
    }).catch(K.fail);
  }

  // ================================================================ Profiles (mine and, for HR, everyone's)
  var PF = [["emp_code", "Employee code"], ["designation", "Designation"], ["blood_group", "Blood group"], ["email", "Work email"], ["phone", "Mobile"], ["department", "Department"], ["doj", "Date of joining", "date"], ["dob", "Date of birth", "date"],
    ["gender", "Gender"], ["address", "Address", "", 1], ["emergency", "Emergency contact", "", 1], ["pan", "PAN"], ["uan", "UAN (PF)"], ["esic_no", "ESIC number"], ["bank_name", "Bank"],
    ["bank_account", "Account number"], ["bank_ifsc", "IFSC"], ["exit_date", "Last working day", "date"]];
  function profileView(empId, back) {
    K.loading();
    K.get("/hrms/profile" + (empId ? "?employee_id=" + empId : "")).then(function (d) {
      var p = d.profile, all = d.can_edit_all, e = d.employee, self = e.id === K.me.id;
      var editable = function (k) { return all || (self && d.self_fields.indexOf(k) >= 0); };
      var h = top(self && !back ? "My profile" : K.esc(name(e)), (e.designation ? K.esc(e.designation) + " · " : "") + (d.manager ? "reports to " + K.esc(name(d.manager)) : "no reporting manager"),
        (back ? '<a class="abtn g" href="#employees">← All employees</a>' : ""));
      h += '<div class="mhead"><div class="card">' + photoPanel(e, p, self || all, self || all) + '</div><div class="mside">' +
        (d.manager ? '<div class="card"><h3>Reports to</h3><div class="pchip">' + avatar(d.manager.id, d.manager.photo, name(d.manager)) + "<div><b>" + K.esc(name(d.manager)) + "</b><span>" + K.esc(d.manager.designation || "") + "</span></div></div></div>" : "") +
        '<div class="card"><h3>' + (self ? "My team" : "Team") + " (" + d.team.length + ")</h3>" + (d.team.length ? d.team.map(function (x) {
          return '<a class="pchip" href="#' + (self ? "myteam/" : "employees/") + x.id + '">' + avatar(x.id, x.photo, name(x)) + "<div><b>" + K.esc(name(x)) + "</b><span>" + K.esc(x.designation || "") + "</span></div></a>";
        }).join("") : '<p class="muted2">Nobody reports to ' + (self ? "you" : "this person") + " yet.</p>") + "</div></div></div>";
      h += '<div class="card" id="detailsCard"><h3>Details</h3><form class="frm" id="prf">' + PF.map(function (f) {
        var v = f[0] === "designation" ? (e.designation || "") : (p[f[0]] || "");
        if (f[0] === "blood_group") return "<label>" + f[1] + '<select name="blood_group"' + (editable("blood_group") ? "" : " disabled") + '><option value="">—</option>' +
          (d.blood_groups || []).map(function (b) { return opt(b, b, b === v); }).join("") + "</select></label>";
        return '<label class="' + (f[3] ? "wide" : "") + '">' + f[1] + '<input name="' + f[0] + '" type="' + (f[2] || "text") + '" value="' + K.esc(v) + '"' + (editable(f[0]) ? "" : " disabled") + "></label>";
      }).join("") + '</form><div class="bar end"><button class="abtn" type="button" id="prsv">Save</button></div><p class="msg" id="prm"></p></div>';
      if (all) h += '<div class="card"><h3>Onboarding checklist</h3><div class="chks">' + d.steps.map(function (s) { return '<label class="chk"><input type="checkbox" data-ob="' + K.esc(s) + '"' + (p.onboarding[s] ? " checked" : "") + "> " + K.esc(s) + "</label>"; }).join("") + "</div></div>";
      h += '<div class="card"><h3>Documents</h3><div class="tblw"><table class="tbl"><tbody>' + (d.docs.length ? d.docs.map(function (x) {
        return "<tr><td><b>" + K.esc(x.doc_type) + "</b><br><span class=\"muted2\">" + K.esc(x.name) + " · " + Math.round(x.size / 1024) + " KB · " + K.when(x.at) + '</span></td><td class="acts"><a class="abtn g sm" target="_blank" rel="noopener" href="' + K.api + "/hrms/docs/file/" + x.id + '">Open</a>' +
          (all ? ' <button class="abtn r sm" type="button" data-ddel="' + x.id + '">Delete</button>' : "") + "</td></tr>";
      }).join("") : '<tr><td class="empty">No documents yet.</td></tr>') + "</tbody></table></div>" +
        '<div class="bar" style="margin-top:10px"><select id="dty">' + d.doc_types.map(function (t) { return opt(t, t, false); }).join("") + '</select><input type="file" id="dfile" accept="application/pdf,image/jpeg,image/png"><button class="abtn" type="button" id="dup">Upload</button><span class="muted2">PDF, JPG or PNG, up to 5 MB</span></div><p class="msg" id="dm"></p></div>';
      K.main.innerHTML = h;
      var again = function () { profileView(empId, back); };
      bindPhoto(e.id, again);
      if ($("toDetails")) $("toDetails").onclick = function (ev) { ev.preventDefault(); $("detailsCard").scrollIntoView({ behavior: "smooth", block: "start" }); var f = $("prf").querySelector("input:not([disabled])"); if (f) setTimeout(function () { f.focus(); }, 400); };
      if ($("genid")) $("genid").onclick = function () { idCardModal(e); };
      $("prsv").onclick = function () {
        var b = {};
        PF.forEach(function (f) { if (editable(f[0])) b[f[0]] = $("prf")[f[0]].value; });
        if (all) { b.onboarding = {}; K.main.querySelectorAll("[data-ob]").forEach(function (c) { b.onboarding[c.getAttribute("data-ob")] = c.checked; }); }
        K.call("PUT", "/hrms/profile/" + e.id, b).then(function () { K.say($("prm"), true, "Saved."); }).catch(function (er) { K.say($("prm"), false, er.message); });
      };
      K.main.onchange = function (ev) {
        if (!ev.target.hasAttribute("data-ob")) return;
        var o = {}; K.main.querySelectorAll("[data-ob]").forEach(function (c) { o[c.getAttribute("data-ob")] = c.checked; });
        K.call("PUT", "/hrms/profile/" + e.id, { onboarding: o });
      };
      $("dup").onclick = function () {
        var f = $("dfile").files[0]; if (!f) { K.say($("dm"), false, "Choose a file."); return; }
        put("/hrms/docs/" + e.id + "?doc_type=" + encodeURIComponent($("dty").value) + "&name=" + encodeURIComponent(f.name.replace(/\.[^.]+$/, "")), f).then(again).catch(function (er) { K.say($("dm"), false, er.message); });
      };
      K.main.onclick = function (ev) { var id = ev.target.getAttribute("data-ddel"); if (id && confirm("Delete this document?")) K.call("DELETE", "/hrms/docs/" + id).then(again); };
    }).catch(K.fail);
  }
  function employees(sub) {
    if (/^\d+$/.test(sub)) return profileView(Number(sub), true);
    K.loading();
    K.get("/hrms/employees").then(function (d) {
      var h = top("Employees", "Profiles, onboarding and documents. Logins and rights are on Users & rights.", isAdmin() || has("users.manage") ? '<a class="abtn g" href="#users">Users & rights</a>' : "");
      h += '<details class="card more"><summary>Employee ID format</summary><p class="muted2">New logins get the next ID automatically; HR can change any ID in the person\'s profile. ' +
        "Use letters, numbers, - / _ and {YYYY} (year), {YY}, {MM} (month), {NNNN} (counter with that many digits). Example: ATE{NNNN} → ATE0007, AGL-{YY}-{NNN} → AGL-26-007.</p>" +
        '<form class="frm" id="cf"><label>Format<input name="emp_code_format" value="' + K.esc(d.code_format || "") + '"></label><label>Next number<input name="emp_code_next" type="number" min="1" value="' + K.esc(d.code_next || "1") + '"></label></form>' +
        '<div class="bar end"><span class="muted2" id="cprev"></span><button class="abtn" type="button" id="csv">Save format</button></div><p class="msg" id="cmsg"></p></details>';
      h += '<div class="bar"><input type="search" id="eq" placeholder="Search name, code, department"></div><div class="tblw"><table class="tbl" id="et"><thead><tr><th>Employee</th><th>Code</th><th>Department</th><th>Joined</th><th>Reports to</th><th>Onboarding</th><th class="num">Docs</th></tr></thead><tbody></tbody></table></div>';
      K.main.innerHTML = h;
      function draw() {
        var q = $("eq").value.toLowerCase();
        $("et").querySelector("tbody").innerHTML = d.items.filter(function (x) { return !q || [x.name, x.username, x.profile.emp_code, x.profile.department, x.designation].join(" ").toLowerCase().indexOf(q) >= 0; }).map(function (x) {
          var ob = x.onboarding_done, tot = d.steps.length;
          return '<tr class="click" data-e="' + x.id + '"><td><div class="pchip in">' + avatar(x.id, x.profile.photo, name(x)) + "<div><b>" + K.esc(name(x)) + "</b>" + (x.active ? "" : " " + pill("inactive", "off")) + "<span>" + K.esc(x.designation || "") + "</span></div></div></td><td>" + K.esc(x.profile.emp_code || "—") +
            "</td><td>" + K.esc(x.profile.department || "") + "</td><td>" + dmy(x.profile.doj) + "</td><td>" + K.esc(x.manager || "") + "</td><td>" + pill(ob + " / " + tot, ob === tot ? "good" : ob ? "warn" : "off") + '</td><td class="num">' + x.docs + "</td></tr>";
        }).join("");
      }
      draw();
      $("eq").oninput = draw;
      function prev() {
        var f = $("cf"), n = Number(f.emp_code_next.value || 1), now = new Date(), s = f.emp_code_format.value;
        s = s.replace("{YYYY}", now.getFullYear()).replace("{YY}", String(now.getFullYear()).slice(2)).replace("{MM}", ("0" + (now.getMonth() + 1)).slice(-2));
        s = /\{(N+)\}/.test(s) ? s.replace(/\{(N+)\}/, function (m, g) { return String(n).padStart(g.length, "0"); }) : s + n;
        $("cprev").textContent = "Next ID will be: " + s.toUpperCase();
      }
      $("cf").oninput = prev; prev();
      $("csv").onclick = function () {
        var f = $("cf");
        K.call("PUT", "/hrms/settings", { values: { emp_code_format: f.emp_code_format.value.trim(), emp_code_next: String(f.emp_code_next.value || 1) } })
          .then(function () { K.say($("cmsg"), true, "Saved."); }).catch(function (er) { K.say($("cmsg"), false, er.message); });
      };
      $("et").onclick = function (e) { var tr = e.target.closest("tr[data-e]"); if (tr) location.hash = "employees/" + tr.getAttribute("data-e"); };
    }).catch(K.fail);
  }

  var VIEWS = { myattendance: attendance, teamattendance: teamAttendance, myleave: myLeave, approvals: approvalsView, leavesetup: leaveAdmin, mypay: myPay, payroll: payroll,
    mytasks: tasks, tickets: tickets, myteam: myTeam, policies: policies, myprofile: function () { profileView(0, false); }, employees: employees };
  window.ATE_HRMS = function (kit, view, sub) {
    K = kit;
    K.main.onclick = K.main.onchange = null;
    (VIEWS[view] || attendance)(sub || "");
  };
})();
