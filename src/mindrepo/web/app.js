(function () {
  "use strict";
  var state = { kind: "all", token: localStorage.getItem("mindrepo-token") || "", readOnly: false };
  var $ = function (s) { return document.querySelector(s); };
  var timer = null;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }

  function askToken() {
    var t = window.prompt("This Mindrepo server needs an access token:");
    if (!t) return Promise.reject(new Error("token required"));
    state.token = t.trim();
    localStorage.setItem("mindrepo-token", state.token);
    return Promise.resolve();
  }

  function api(path, opts) {
    opts = opts || {};
    opts.headers = opts.headers || {};
    if (state.token) opts.headers["X-Mindrepo-Token"] = state.token;
    return fetch(path, opts).then(function (r) {
      if (r.status === 401) {
        return askToken().then(function () { return api(path, opts); });
      }
      return r.json().then(function (j) {
        if (!r.ok) {
          var e = new Error(j.error || r.statusText);
          e.status = r.status;
          e.body = j;
          throw e;
        }
        return j;
      });
    });
  }

  function addMarked(node, s) {
    var parts = String(s || "").split(/[\u0001\u0002]/);
    parts.forEach(function (p, i) {
      if (!p) return;
      if (i % 2) node.appendChild(el("mark", "", p));
      else node.appendChild(document.createTextNode(p));
    });
  }

  function chips(tags) {
    var box = el("div", "chips");
    (tags || []).forEach(function (t) { box.appendChild(el("span", "chip", t)); });
    return box;
  }

  function renderResults(list) {
    var ul = $("#results");
    ul.textContent = "";
    list.forEach(function (r) {
      var li = el("li");
      var b = el("button", "item");
      b.type = "button";
      var t = el("div", "title");
      t.appendChild(el("span", "badge", r.kind));
      t.appendChild(document.createTextNode(r.title || r.key));
      b.appendChild(t);
      var snip = el("div", "snip");
      addMarked(snip, r.snippet || r.description);
      b.appendChild(snip);
      if (r.tags && r.tags.length) b.appendChild(chips(r.tags));
      b.addEventListener("click", function () { openItem(r.kind, r.key); });
      li.appendChild(b);
      ul.appendChild(li);
    });
  }

  function search() {
    var q = $("#q").value.trim();
    var url = "/api/search?kind=" + encodeURIComponent(state.kind) + "&q=" + encodeURIComponent(q);
    $("#status").textContent = "Searching…";
    api(url).then(function (j) {
      renderResults(j.results);
      $("#status").textContent = j.results.length
        ? j.results.length + (q ? " result(s)" : " most recent")
        : "Nothing found.";
    }).catch(function (e) {
      $("#status").textContent = "Could not load: " + e.message;
    });
  }

  var PLURAL = { memory: "memories", skill: "skills", prompt: "prompts" };

  function showDetail(node) {
    var body = $("#detail-body");
    body.textContent = "";
    body.appendChild(node);
    document.body.classList.add("has-detail");
    $("#detail").scrollTop = 0;
  }

  function openItem(kind, key) {
    api("/api/" + PLURAL[kind] + "/" + encodeURIComponent(key)).then(function (d) {
      var box = el("div");
      box.appendChild(el("h2", "", d.title || d.key));
      var meta = [kind, d.date, d.source].filter(Boolean).join(" · ");
      box.appendChild(el("div", "meta", meta));
      if (d.description) box.appendChild(el("p", "", d.description));
      if (d.tags && d.tags.length) box.appendChild(chips(d.tags));
      var pre = el("pre", "body", d.body);
      box.appendChild(pre);
      if (kind === "skill" && d.files) {
        var files = el("div", "files");
        d.files.forEach(function (f) {
          var b = el("button", "btn", f);
          b.type = "button";
          b.addEventListener("click", function () {
            api("/api/skills/" + encodeURIComponent(key) + "?file=" + encodeURIComponent(f))
              .then(function (x) { pre.textContent = x.content; })
              .catch(function (e) { pre.textContent = e.message; });
          });
          files.appendChild(b);
        });
        box.insertBefore(files, pre);
      }
      var row = el("div", "row");
      var copy = el("button", "btn", "Copy");
      copy.type = "button";
      copy.addEventListener("click", function () {
        if (navigator.clipboard) navigator.clipboard.writeText(pre.textContent);
        copy.textContent = "Copied";
      });
      row.appendChild(copy);
      if (kind === "memory" && !state.readOnly) {
        var del = el("button", "btn danger", "Forget");
        del.type = "button";
        del.addEventListener("click", function () {
          if (!window.confirm("Forget this memory?")) return;
          api("/api/memories/" + encodeURIComponent(key), { method: "DELETE" }).then(function () {
            document.body.classList.remove("has-detail");
            $("#detail-body").textContent = "";
            search();
          }).catch(function (e) { window.alert(e.message); });
        });
        row.appendChild(del);
      }
      box.appendChild(row);
      showDetail(box);
    }).catch(function (e) { showDetail(el("p", "empty", e.message)); });
  }

  function save(force) {
    var tags = $("#add-tags").value.split(",").map(function (s) { return s.trim(); }).filter(Boolean);
    var payload = { text: $("#add-text").value, tags: tags, source: "web", force: !!force };
    api("/api/memories", { method: "POST", headers: { "Content-Type": "application/json" },
                           body: JSON.stringify(payload) })
      .then(function () {
        $("#add-dialog").close();
        $("#add-text").value = "";
        $("#add-tags").value = "";
        search();
      })
      .catch(function (e) {
        if (e.status === 409 && e.body) {
          if (window.confirm("Looks like a duplicate of " + e.body.duplicate_of +
                             " (" + e.body.similarity + "). Save anyway?")) save(true);
        } else {
          $("#add-msg").textContent = e.message;
        }
      });
  }

  function setNet() {
    $("#net").hidden = navigator.onLine;
  }

  function init() {
    $("#search-form").addEventListener("submit", function (e) { e.preventDefault(); search(); });
    $("#q").addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(search, 200);
    });
    $("#tabs").addEventListener("click", function (e) {
      var b = e.target.closest(".tab");
      if (!b) return;
      document.querySelectorAll(".tab").forEach(function (t) { t.classList.remove("active"); });
      b.classList.add("active");
      state.kind = b.dataset.kind;
      search();
    });
    $("#back").addEventListener("click", function () { document.body.classList.remove("has-detail"); });
    $("#btn-add").addEventListener("click", function () { $("#add-msg").textContent = ""; $("#add-dialog").showModal(); });
    $("#add-cancel").addEventListener("click", function () { $("#add-dialog").close(); });
    $("#add-form").addEventListener("submit", function (e) { e.preventDefault(); save(false); });
    window.addEventListener("online", setNet);
    window.addEventListener("offline", setNet);
    setNet();
    api("/api/config").then(function (c) {
      state.readOnly = c.readOnly;
      $("#btn-add").hidden = c.readOnly;
    }).catch(function () {}).then(search);
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    }
  }

  init();
})();
