/* Agile Tech Expert - Product licenses (staff portal; admin + accounts roles).
   Client accounts, payment details and signed license keys for webco. No price is fixed here:
   the amount is whatever the client paid for this key. */
(function () {
  "use strict";
  var K, S = { sub: "licenses" };
  var SUBS = [
    { id: "licenses", label: "Licenses" }, { id: "issue", label: "+ Generate key" }, { id: "clients", label: "Client accounts" },
    { id: "cloud", label: "Cloud usage" }
  ];
  function $(id) { return document.getElementById(id); }
  function opt(v, label, sel) { return '<option value="' + K.esc(v) + '"' + (sel ? " selected" : "") + ">" + K.esc(label) + "</option>"; }
  // dates as local YYYY-MM-DD (toISOString would shift a day in IST)
  function ymd(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function addDays(iso, n) { var d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return ymd(d); }
  // "3 months from 10 Nov" = till 9 Feb (inclusive validity)
  function addMonths(iso, n) { var d = new Date(iso + "T12:00:00"), day = d.getDate(); d.setDate(1); d.setMonth(d.getMonth() + n); d.setDate(Math.min(day, new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate())); d.setDate(d.getDate() - 1); return ymd(d); }
  function pill(x) {
    if (x.status !== "active") return '<span class="pill off">' + K.esc(x.status) + "</span>";
    if (x.days_left < 0) return '<span class="pill bad">ended</span>';
    if (x.days_left <= 7) return '<span class="pill warn">' + x.days_left + " days left</span>";
    return '<span class="pill good">active</span>';
  }

  function load() {
    return Promise.all([K.get("/licenses/meta"), K.get("/licenses/clients")]).then(function (r) { S.meta = r[0]; S.clients = r[1].items; });
  }
  function shell(inner) {
    var tabs = SUBS.map(function (t) { return '<button type="button" class="abtn ' + (t.id === S.sub ? "" : "g") + '" data-sub="' + t.id + '">' + K.esc(t.label) + "</button>"; }).join("");
    var warn = S.meta && !S.meta.signing ? '<div class="note"><b>Key signing is off.</b> ' + K.esc(S.meta.signing_problem) + " Accounts and payments still work.</div>" : "";
    K.main.innerHTML = K.head("Product licenses", "Client accounts, payments and license keys for webco (product code <b>webco</b>). Every key is saved here, so a lost key can be downloaded again.") +
      warn + '<div class="bar bsubs">' + tabs + "</div>" + inner;
  }
  function go(sub, arg) {
    S.sub = sub; S.click = S.change = null;
    K.main.onclick = function (e) { var b = e.target.closest("[data-sub]"); if (b) { go(b.getAttribute("data-sub")); return; } if (S.click) S.click(e); };
    K.main.onchange = function (e) { if (S.change) S.change(e); };
    K.main.oninput = null; K.main.onkeydown = null;
    K.loading();
    load().then(function () { VIEW[sub](arg); }).catch(K.fail);
  }
  var VIEW = {};
  // what the client bought, for the license list (full names in the tooltip)
  function modsCell(x) {
    var f = x.features || [];
    if (x.kind === "master" || f.indexOf("all") >= 0) return '<span class="pill voice">all</span>';
    if (!f.length) return '<span class="muted2">basic only</span>';
    var mods = (S.meta.products[0] || {}).modules || {};
    return '<span title="' + K.esc(f.map(function (k) { return mods[k] || k; }).join(", ")) + '">' + f.length + " module" + (f.length === 1 ? "" : "s") + "</span>";
  }

  // ============================================================= licenses list
  VIEW.licenses = function () {
    K.get("/licenses").then(function (d) {
      var L = d.items, active = L.filter(function (x) { return x.status === "active" && x.days_left >= 0; });
      var soon = active.filter(function (x) { return x.days_left <= 30; });
      var h = '<div class="kpis">' + K.kpi("Active keys", K.num(active.length)) + K.kpi("Ending in 30 days", K.num(soon.length), "renew these", soon.length ? "warn" : "good") +
        K.kpi("Client accounts", K.num(S.clients.length)) + K.kpi("Master keys active", K.num(active.filter(function (x) { return x.kind === "master"; }).length), "your own cloud server") + "</div>";
      h += '<div class="bar"><input type="search" id="lq" placeholder="Search client, server ID or license number"></div>';
      h += '<div class="tblw"><table class="tbl"><thead><tr><th>License</th><th>Client</th><th>Kind</th><th>Server ID</th><th>Valid</th><th class="num">Seats</th><th>Modules</th><th>Payment</th><th>Status</th><th></th></tr></thead><tbody id="ltb"></tbody></table></div><p class="msg" id="lmsg"></p>';
      shell(h);
      function draw() {
        var q = $("lq").value.trim().toLowerCase();
        var rows = L.filter(function (x) { return !q || (x.license_id + " " + x.client + " " + x.server_id).toLowerCase().indexOf(q) >= 0; });
        $("ltb").innerHTML = rows.length ? rows.map(function (x) {
          var pay = x.pay_mode === "none" ? '<span class="muted2">none</span>' : K.inr(x.pay_amount) + '<br><span class="muted2">' + K.esc((S.meta.pay_modes[x.pay_mode] || x.pay_mode) + " " + (x.pay_utr || x.pay_ref || x.pay_cheque || "")) + "</span>";
          return "<tr><td><b>" + K.esc(x.license_id) + '</b><br><span class="muted2">' + K.esc(x.created_by) + "</span></td><td>" + K.esc(x.client) + ' <span class="muted2">' + K.esc(x.client_code) + "</span></td>" +
            "<td>" + (x.kind === "master" ? '<span class="pill voice">master</span>' : "client") + "</td><td><code>" + K.esc(x.server_id) + "</code></td>" +
            "<td>" + K.esc(x.valid_from) + " → " + K.esc(x.valid_till) + '</td><td class="num">' + K.num(x.seats) + (x.channels ? '<br><span class="muted2">' + x.channels + " ch</span>" : "") + "</td><td>" + modsCell(x) + "</td><td>" + pay + "</td><td>" + pill(x) + '</td><td class="acts">' +
            '<a class="abtn sm g" href="' + K.api + "/licenses/" + x.id + '/key">Key</a> ' +
            (x.status === "active" ? '<button class="abtn sm" type="button" data-renew="' + x.id + '">Renew</button> ' : "") +
            (x.status === "active" && x.kind === "client" && K.me.role === "admin" ? '<button class="abtn sm" type="button" data-recover="' + x.id + '" title="One-time key when all admins of this client are locked out">Recovery</button> ' : "") +
            (x.status === "active" && K.me.role === "admin" ? '<button class="abtn sm r" type="button" data-revoke="' + x.id + '">Revoke</button>' : "") + "</td></tr>";
        }).join("") : '<tr><td colspan="10" class="empty">No keys yet. Click <b>+ Generate key</b>.</td></tr>';
      }
      draw();
      S.change = null;
      $("lq").oninput = draw;
      S.click = function (e) {
        var t = e.target;
        if (t.getAttribute("data-renew")) { go("issue", { renew: L.filter(function (x) { return String(x.id) === t.getAttribute("data-renew"); })[0] }); return; }
        if (t.getAttribute("data-recover")) {
          var user = prompt("Admin username on the client's webco to recover:");
          if (!user) return;
          var owner = confirm("Also make " + user + " the owner account?\n\nOK = yes, Cancel = no");
          var reason = prompt("Who asked, and how was it checked? (for example: director R. Sharma, called back on the registered number)");
          if (!reason || reason.trim().length < 10) { K.say($("lmsg"), false, "Write who asked and how it was checked (10 characters or more)."); return; }
          K.call("POST", "/licenses/" + t.getAttribute("data-recover") + "/recovery", { username: user, owner: owner, hours: 24, reason: reason })
            .then(function (r) { prompt("One-time recovery key " + r.id + " (valid till " + r.expires + "). Copy it and give it only to the person you checked:", r.key); })
            .catch(function (er) { K.say($("lmsg"), false, er.message); });
          return;
        }
        if (t.getAttribute("data-revoke")) {
          var why = prompt("Why is this key being revoked? (lost server, unpaid, replaced…)");
          if (!why) return;
          K.call("POST", "/licenses/" + t.getAttribute("data-revoke") + "/revoke", { reason: why })
            .then(function (r) { alert(r.note); go("licenses"); }).catch(function (er) { K.say($("lmsg"), false, er.message); });
        }
      };
    }).catch(K.fail);
  };

  // ============================================================= generate a key
  VIEW.issue = function (arg) {
    var r = (arg && arg.renew) || null;
    var prod = S.meta.products[0];
    var today = S.meta.today;
    var from = r ? (r.valid_till >= today ? addDays(r.valid_till, 1) : today) : today;
    var mods = prod.modules;
    // a new key starts with the basic dialer only: tick exactly what the client bought (purchase order)
    var feats = r ? r.features : [];
    if (!S.clients.length) { shell('<div class="card"><p>Create the client account first.</p><button class="abtn" type="button" data-sub="clients">Client accounts</button></div>'); return; }
    var h = '<form id="lf" class="card" novalidate><h3>' + (r ? "Renew " + K.esc(r.license_id) : "Generate a license key") + "</h3>" +
      '<div class="frm">' +
      '<label>Client account<select name="party_id">' + S.clients.map(function (c) { return opt(c.id, c.name + " · " + c.code, r ? c.id === r.party_id : !!(arg && arg.party === c.id)); }).join("") + "</select></label>" +
      '<label>Product<select name="product">' + S.meta.products.map(function (p) { return opt(p.code, p.name + (p.item ? " · " + p.item.code : "")); }).join("") + "</select></label>" +
      '<label>Kind<select name="kind">' + opt("client", "Client server", !r || r.kind === "client") + opt("master", "Master — our own cloud server", r && r.kind === "master") + "</select></label>" +
      '<label>Server ID (from the webco lock screen)<input name="server_id" placeholder="WBC-XXXX-XXXX-XXXX-XXXX" value="' + K.esc(r ? r.server_id : "") + '" autocomplete="off" spellcheck="false"></label>' +
      '<label>Valid from<input type="date" name="valid_from" value="' + from + '"></label>' +
      '<label>Valid till<input type="date" name="valid_till" value="' + addMonths(from, 3) + '"></label>' +
      '<label>Quick validity<select id="lquick">' + opt("", "— pick —") + opt("1", "1 month") + opt("3", "3 months") + opt("6", "6 months") + opt("12", "12 months") + "</select></label>" +
      '<label>Calling seats (logins that can call customers; other logins are free)<input type="number" name="seats" min="1" value="' + (r ? r.seats : 10) + '"></label>' +
      '<label>Channels (calls at once, empty = no limit)<input type="number" name="channels" min="1" value="' + (r && r.channels ? r.channels : "") + '"></label>' +
      "</div>" +
      '<div id="lmods"><p class="muted2" style="margin:12px 0 4px"><b>Modules in this key</b> — tick only what the client bought (PO). The client sees and can use nothing else.</p>' +
      '<p class="muted2" style="margin:0 0 8px">Always included (basic): ' + K.esc(prod.basic || "WebRTC dialer") + '.</p>' +
      '<div class="bar" style="margin:0 0 8px"><button class="abtn g" type="button" id="lm-none">Basic only</button><button class="abtn g" type="button" id="lm-all">Select all</button></div>' +
      Object.keys(prod.groups || { Modules: Object.keys(mods) }).map(function (g) {
        var keys = (prod.groups ? prod.groups[g] : Object.keys(mods)).filter(function (k) { return k !== "cloud" && mods[k]; });
        return '<p class="muted2" style="margin:10px 0 4px"><b>' + K.esc(g) + '</b></p><div>' + keys.map(function (k) {
          return '<label class="chk"><input type="checkbox" name="feat" value="' + k + '"' + (feats.indexOf(k) >= 0 || feats.indexOf("all") >= 0 ? " checked" : "") + "> " + K.esc(mods[k]) + "</label>";
        }).join("") + "</div>";
      }).join("") + "</div>" +
      '<p class="muted2" id="lmaster" hidden>A master key has every module plus <b>cloud</b>. Keep it to 6 or 12 months and make a new one before it ends. Your cloud customers are not affected when you change it.</p>' +
      '<h3 style="margin-top:16px">Payment received</h3><div class="frm">' +
      '<label>Mode<select name="mode">' + Object.keys(S.meta.pay_modes).map(function (k) { return opt(k, S.meta.pay_modes[k], k === "upi"); }).join("") + "</select></label>" +
      '<label data-p="amt">Amount (₹)<input type="number" name="amount" min="0" step="0.01"></label>' +
      '<label data-p="amt">Payment date<input type="date" name="date" value="' + today + '"></label>' +
      '<label data-p="upi online">UPI / gateway transaction ID<input name="txn_ref" autocomplete="off"></label>' +
      '<label data-p="neft rtgs imps">UTR number<input name="utr" autocomplete="off" style="text-transform:uppercase"></label>' +
      '<label data-p="cheque">Cheque number<input name="cheque_no"></label>' +
      '<label data-p="cheque neft rtgs imps">Bank<input name="bank"></label>' +
      '<label class="wide">Notes<textarea name="notes" rows="2" placeholder="Invoice number, who paid, anything else"></textarea></label>' +
      '<label class="chk wide" data-p="amt"><input type="checkbox" name="record_receipt" checked> Also enter this as a receipt in Billing (account ledger)</label>' +
      "</div>" +
      (S.meta.pq ? '<label class="chk wide" style="margin-top:10px"><input type="checkbox" name="pq" checked> Post-quantum key (Ed25519 + ML-DSA). Untick only for a server still on webco older than 0.36.</label>'
        : '<div class="note" style="margin-top:10px"><b>Post-quantum signing is off.</b> ' + K.esc(S.meta.pq_problem || "") + "</div>") +
      '<div class="bar" style="margin-top:14px"><button class="abtn" type="submit"' + (S.meta.signing ? "" : " disabled") + ">Generate key</button>" +
      '<button class="abtn g" type="button" data-sub="licenses">Cancel</button></div><p class="msg" id="lmsg"></p></form><div id="lout"></div>';
    shell(h);
    var f = $("lf");
    function sync() {
      var m = f.mode.value;
      f.querySelectorAll("[data-p]").forEach(function (el) {
        var on = el.getAttribute("data-p").split(" ");
        el.hidden = !(on.indexOf(m) >= 0 || (on.indexOf("amt") >= 0 && m !== "none"));
      });
      var master = f.kind.value === "master";
      $("lmods").hidden = master; $("lmaster").hidden = !master;
    }
    sync();
    $("lm-none").onclick = function () { f.querySelectorAll('input[name="feat"]').forEach(function (i) { i.checked = false; }); };
    $("lm-all").onclick = function () { f.querySelectorAll('input[name="feat"]').forEach(function (i) { i.checked = true; }); };
    S.change = function (e) {
      if (e.target.name === "mode" || e.target.name === "kind") sync();
      if (e.target.id === "lquick" && e.target.value) f.valid_till.value = addMonths(f.valid_from.value || today, Number(e.target.value));
    };
    f.onsubmit = function (e) {
      e.preventDefault();
      var picked = Array.prototype.map.call(f.querySelectorAll('input[name="feat"]:checked'), function (i) { return i.value; });
      var body = {
        party_id: Number(f.party_id.value), product: f.product.value, kind: f.kind.value, server_id: f.server_id.value.trim().toUpperCase(),
        valid_from: f.valid_from.value, valid_till: f.valid_till.value, seats: Number(f.seats.value), channels: f.channels.value ? Number(f.channels.value) : null,
        features: picked, replaces_id: r ? r.id : null, pq: f.pq ? f.pq.checked : false,
        payment: { mode: f.mode.value, amount: Number(f.amount.value || 0), date: f.date.value, txn_ref: f.txn_ref.value.trim(), utr: f.utr.value.trim().toUpperCase(),
                   cheque_no: f.cheque_no.value.trim(), bank: f.bank.value.trim(), notes: f.notes.value.trim(), record_receipt: f.record_receipt.checked }
      };
      var btn = f.querySelector('button[type="submit"]'); btn.disabled = true;
      K.call("POST", "/licenses", body).then(function (res) {
        f.hidden = true;
        $("lout").innerHTML = '<div class="card"><h3>Key ready · ' + K.esc(res.license_id) + "</h3>" +
          '<p class="muted2">Send this to the client (or paste it yourself) in webco → License. It works only on server <b>' + K.esc(body.server_id) + "</b>.</p>" +
          '<textarea id="lkey" rows="5" readonly style="width:100%;font:12px ui-monospace,monospace;padding:10px;border:1px solid #cfe1df;border-radius:9px">' + K.esc(res.key) + "</textarea>" +
          '<div class="bar" style="margin-top:10px"><button class="abtn" type="button" id="lcopy">Copy key</button><a class="abtn g" href="' + K.api + "/licenses/" + res.id + '/key">Download .txt</a>' +
          '<button class="abtn g" type="button" data-sub="licenses">Back to licenses</button></div>' + (res.receipt_id ? '<p class="msg ok">Receipt entered in Billing.</p>' : "") + "</div>";
        $("lcopy").onclick = function () { var t = $("lkey"); t.select(); try { navigator.clipboard.writeText(t.value); } catch (er) { document.execCommand("copy"); } this.textContent = "Copied"; };
      }).catch(function (er) { btn.disabled = false; K.say($("lmsg"), false, er.message); });
    };
  };

  // ============================================================= client accounts
  VIEW.clients = function (arg) {
    var ed = arg && arg.edit ? S.clients.filter(function (c) { return c.id === arg.edit; })[0] : null;
    var v = function (k) { return K.esc(ed ? ed[k] || "" : ""); };
    var h = '<form id="cf" class="card" novalidate><h3>' + (ed ? "Edit " + K.esc(ed.name) : "New client account") + '</h3><div class="frm">' +
      '<label>Company name *<input name="name" value="' + v("name") + '" required></label>' +
      '<label>Company phone *<input name="phone" inputmode="tel" value="' + v("phone") + '"></label>' +
      '<label>Email *<input name="email" type="email" value="' + v("email") + '"></label>' +
      '<label>Contact person<input name="contact_name" value="' + v("contact_name") + '"></label>' +
      '<label>GST number (optional)<input name="gstin" maxlength="15" style="text-transform:uppercase" value="' + v("gstin") + '"></label>' +
      '<label>MSME / Udyam number (optional)<input name="msme" placeholder="UDYAM-UP-00-0000000" style="text-transform:uppercase" value="' + v("msme") + '"></label>' +
      '<label>Company PAN (optional)<input name="pan" maxlength="10" style="text-transform:uppercase" value="' + v("pan") + '"></label>' +
      '<label class="wide">Address<textarea name="address" rows="2">' + v("address") + "</textarea></label></div>" +
      '<div class="bar" style="margin-top:12px"><button class="abtn" type="submit">' + (ed ? "Save" : "Create account") + "</button>" + (ed ? '<button class="abtn g" type="button" data-sub="clients">Cancel</button>' : "") + '</div><p class="msg" id="cmsg"></p></form>';
    h += '<div class="tblw"><table class="tbl"><thead><tr><th>Account</th><th>Phone / email</th><th>GST · PAN · MSME</th><th class="num">Active keys</th><th>Key ends</th><th></th></tr></thead><tbody>' +
      (S.clients.length ? S.clients.map(function (c) {
        return "<tr><td><b>" + K.esc(c.name) + '</b><br><span class="muted2">' + K.esc(c.code) + (c.contact_name ? " · " + K.esc(c.contact_name) : "") + "</span></td><td>" + K.esc(c.phone || "") + '<br><span class="muted2">' + K.esc(c.email || "") + "</span></td>" +
          '<td><span class="muted2">' + [c.gstin, c.pan, c.msme].filter(Boolean).map(K.esc).join(" · ") + '</span></td><td class="num">' + K.num(c.licenses) + "</td><td>" + K.esc(c.valid_till || "—") + '</td><td class="acts">' +
          '<button class="abtn sm g" type="button" data-cedit="' + c.id + '">Edit</button> <button class="abtn sm" type="button" data-ckey="' + c.id + '">Generate key</button></td></tr>';
      }).join("") : '<tr><td colspan="6" class="empty">No accounts yet.</td></tr>') + "</tbody></table></div>";
    shell(h);
    S.click = function (e) {
      var t = e.target;
      if (t.getAttribute("data-cedit")) { go("clients", { edit: Number(t.getAttribute("data-cedit")) }); return; }
      if (t.getAttribute("data-ckey")) { go("issue", { renew: null, party: Number(t.getAttribute("data-ckey")) }); }
    };
    var f = $("cf");
    f.onsubmit = function (e) {
      e.preventDefault();
      var body = {}; ["name", "phone", "email", "contact_name", "gstin", "msme", "pan", "address"].forEach(function (k) { body[k] = f[k].value.trim(); });
      K.call(ed ? "PATCH" : "POST", ed ? "/licenses/clients/" + ed.id : "/licenses/clients", body)
        .then(function () { go("clients"); }).catch(function (er) { K.say($("cmsg"), false, er.message); });
    };
  };

  // ============================================================= cloud usage (from our webco cloud server)
  VIEW.cloud = function () {
    var m = ymd(new Date()).slice(0, 7);
    shell('<div class="bar"><input type="month" id="cm" value="' + m + '"><button class="abtn" type="button" id="cgo">Show</button></div><div id="cbody"><p class="empty">Loading…</p></div><p class="msg" id="cmsg"></p>');
    function show() {
      K.get("/licenses/cloud/usage?month=" + $("cm").value).then(function (d) {
        $("cbody").innerHTML = '<div class="tblw"><table class="tbl"><thead><tr><th>Customer</th><th>Status</th><th class="num">Agents</th><th class="num">Calls</th><th class="num">Answered</th><th class="num">Billed min</th><th>Pulse</th><th></th></tr></thead><tbody>' +
          (d.usage || []).map(function (u) {
            return "<tr><td><b>" + K.esc(u.tenant) + '</b> <span class="muted2">' + K.esc(u.code) + "</span></td><td>" + (u.status === "active" ? '<span class="pill good">active</span>' : '<span class="pill bad">' + K.esc(u.status) + "</span>") +
              '</td><td class="num">' + u.agents + (u.seats ? " / " + u.seats : "") + '</td><td class="num">' + K.num(u.calls) + '</td><td class="num">' + K.num(u.answered) + '</td><td class="num"><b>' + u.billed_minutes + "</b></td><td>" + u.billing_pulse + 's</td><td class="acts">' +
              (K.me.role === "admin" ? '<button class="abtn sm ' + (u.status === "active" ? "r" : "") + '" type="button" data-cs="' + K.esc(u.code) + '" data-to="' + (u.status === "active" ? "suspended" : "active") + '">' + (u.status === "active" ? "Suspend" : "Activate") + "</button>" : "") + "</td></tr>";
          }).join("") + "</tbody></table></div><p class=\"muted2\">Use the billed minutes for the invoice in Billing. Minutes are rounded per call to each customer's pulse.</p>";
      }).catch(function (er) { $("cbody").innerHTML = '<div class="note">' + K.esc(er.message) + "</div>"; });
    }
    $("cgo").onclick = show;
    show();
    S.click = function (e) {
      var t = e.target;
      if (!t.getAttribute("data-cs")) return;
      if (!confirm((t.getAttribute("data-to") === "suspended" ? "Suspend " : "Activate ") + t.getAttribute("data-cs") + "?")) return;
      K.call("POST", "/licenses/cloud/customers/" + t.getAttribute("data-cs") + "/status", { status: t.getAttribute("data-to") })
        .then(show).catch(function (er) { K.say($("cmsg"), false, er.message); });
    };
  };

  window.ATE_LICENSES = function (kit) { K = kit; go(S.sub || "licenses"); };
})();
