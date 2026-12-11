"use strict";
// TikTok LIVE tab: per-source username, Start/Stop, live metrics, chart, CSV export.
(function () {
  var pv = window.PeakView;
  if (!pv) return;
  var STATE_MS = 1500;
  var HISTORY_MS = 5000;
  var MAX_POINTS = 8640;   // 12 hours of 5-second samples per chart (matches the server buffer)
  var STATUS = {
    connecting: ["Connecting", "s-wait"],
    live: ["Live", "s-live"],
    reconnecting: ["Reconnecting", "s-wait"],
    offline: ["Offline", "s-off"],
    error: ["Error", "s-err"],
    stopped: ["Stopped", "s-off"]
  };

  var el = pv.el;
  var cards = {};        // source -> {root, refs..., chart, points, next, session}
  var listKey = "";

  function $(id) { return document.getElementById(id); }
  function visible() { return !$("tab-tiktok").hidden; }

  function duration(sec) {
    sec = Math.max(0, sec | 0);
    var h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
    return h + ":" + String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
  }

  function stat(label) {
    var box = el("div", "tt-stat");
    var value = el("div", "tt-stat-v num", "--");
    box.append(el("div", "tt-stat-l", label), value);
    return { box: box, value: value };
  }

  function buildCard(row) {
    var c = { source: row.source, points: [], next: 0, session: null, chart: null };
    var root = el("article", "tt-card");
    var head = el("div", "tt-head");
    c.pill = el("span", "tt-pill s-off", "Belum aktif");
    head.append(el("h2", "tt-src", row.source), c.pill);

    var form = el("form", "tt-form");
    c.input = el("input", "tt-input");
    c.input.type = "text";
    c.input.placeholder = "username atau https://www.tiktok.com/@user/live";
    c.input.autocomplete = "off";
    c.input.spellcheck = false;
    c.input.value = row.username || "";
    c.start = el("button", "btn primary", "Start");
    c.start.type = "submit";
    c.stop = el("button", "btn", "Stop");
    c.stop.type = "button";
    form.append(c.input, c.start, c.stop);
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      send({ action: "start", source: c.source, username: c.input.value }, c);
    });
    c.stop.addEventListener("click", function () { send({ action: "stop", source: c.source }, c); });

    c.msg = el("div", "tt-msg");
    c.current = el("div", "tt-current num", "--");
    var grid = el("div", "tt-stats");
    c.peak = stat("Peak");
    c.avg = stat("Average");
    c.dur = stat("Durasi");
    c.updated = stat("Update (WIB)");
    grid.append(c.peak.box, c.avg.box, c.dur.box, c.updated.box);

    var chartWrap = el("div", "tt-chart");
    c.canvas = el("canvas");
    c.canvas.setAttribute("aria-label", "Grafik penonton TikTok " + row.source);
    chartWrap.appendChild(c.canvas);

    var foot = el("div", "tt-foot");
    c.csv = el("button", "btn", "Export CSV");
    c.csv.type = "button";
    c.csv.addEventListener("click", function () { downloadCsv(c); });
    foot.appendChild(c.csv);

    c.body = el("div", "tt-body");
    c.body.append(c.current, grid, chartWrap, foot);
    root.append(head, form, c.msg, c.body);
    c.root = root;
    return c;
  }

  function ensureChart(c) {
    if (c.chart || typeof Chart === "undefined") return;
    c.chart = new Chart(c.canvas, {
      type: "line",
      data: { labels: [], datasets: [{ label: c.source, data: [], borderColor: "#ff2c55", backgroundColor: "#ff2c55" }] },
      options: {
        animation: false,
        maintainAspectRatio: false,
        spanGaps: false,   // stale/offline samples stay visible as gaps
        elements: { point: { radius: 0 }, line: { borderWidth: 2, tension: 0.15 } },
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: "#8b9aa9", maxTicksLimit: 6, autoSkip: true }, grid: { color: "#2d3a47" } },
          y: { ticks: { color: "#8b9aa9", callback: function (v) { return pv.nf.format(v); } },
               grid: { color: "#2d3a47" } }
        }
      }
    });
  }

  function resetSeries(c) {
    c.points = [];
    c.next = 0;
    if (c.chart) {
      c.chart.data.labels = [];
      c.chart.data.datasets[0].data = [];
      c.chart.update("none");
    }
  }

  function renderCard(c, row) {
    var mon = row.monitor;
    if (document.activeElement !== c.input && row.username && !c.input.value) c.input.value = row.username;
    c.body.hidden = !mon;
    if (!mon) {
      c.pill.className = "tt-pill s-off";
      c.pill.textContent = "Belum aktif";
      c.msg.textContent = "";
      return;
    }
    var session = mon.username + "@" + mon.started_at;
    if (c.session !== session) {   // new Start = new session, fresh chart
      c.session = session;
      resetSeries(c);
    }
    var st = mon.stale ? ["Stale", "s-stale"] : (STATUS[mon.status] || [mon.status, "s-off"]);
    c.pill.className = "tt-pill " + st[1];
    c.pill.textContent = st[0];
    c.current.textContent = pv.fmt(mon.current);
    c.current.classList.toggle("dim", mon.stale || mon.status !== "live");
    c.peak.value.textContent = pv.fmt(mon.peak);
    c.avg.value.textContent = pv.fmt(mon.average);
    c.dur.value.textContent = duration(mon.duration);
    c.updated.value.textContent = mon.last_updated ? mon.last_updated.slice(11) : "--";
    var note = "@" + mon.username;
    if (mon.stale) note += " — data tidak diperbarui, angka terakhir ditandai stale";
    else if (mon.status === "offline") note += " — tidak sedang LIVE, dicek ulang otomatis";
    else if (mon.status === "reconnecting") note += " — koneksi terputus, menyambung ulang (riwayat tetap)";
    if (mon.error) note += " — " + mon.error;
    c.msg.textContent = note;
    c.msg.classList.toggle("err", mon.status === "error");
    ensureChart(c);
  }

  function render(data) {
    var host = $("tt-list");
    if (!data.enabled) {
      host.replaceChildren(el("p", "tt-note", "Fitur TikTok tidak tersedia di PeakView ini."));
      listKey = "";
      return;
    }
    var key = data.sources.map(function (r) { return r.source; }).join("|");
    if (key !== listKey) {
      listKey = key;
      Object.keys(cards).forEach(function (s) { if (cards[s].chart) cards[s].chart.destroy(); });
      cards = {};
      host.replaceChildren();
      data.sources.forEach(function (row) {
        cards[row.source] = buildCard(row);
        host.appendChild(cards[row.source].root);
      });
    }
    data.sources.forEach(function (row) { renderCard(cards[row.source], row); });
  }

  function applyHistory(c, data) {
    if (!c.chart || !data.points.length) { c.next = data.next; return; }
    c.next = data.next;
    c.points = c.points.concat(data.points);
    if (c.points.length > MAX_POINTS) c.points = c.points.slice(c.points.length - MAX_POINTS);
    c.chart.data.labels = c.points.map(function (p) { return p.t.slice(11); });
    c.chart.data.datasets[0].data = c.points.map(function (p) { return p.viewers; });
    c.chart.update("none");
  }

  function pollState() {
    if (!visible()) return;
    return pv.getJson("/api/tiktok").then(render).catch(function () {});
  }

  function pollHistory() {
    if (!visible()) return;
    var jobs = Object.keys(cards).filter(function (s) { return cards[s].session && cards[s].chart; })
      .map(function (s) {
        var c = cards[s];
        var session = c.session;
        return pv.getJson("/api/tiktok/history?source=" + encodeURIComponent(s) + "&since=" + c.next)
          .then(function (data) { if (c.session === session) applyHistory(c, data); })
          .catch(function () {});
      });
    return Promise.all(jobs);
  }

  function send(body, c) {
    c.start.disabled = c.stop.disabled = true;
    c.msg.textContent = body.action === "start" ? "Menghubungkan…" : "Menghentikan…";
    c.msg.classList.remove("err");
    pv.api("/api/tiktok", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok) {
          var why = { invalid_username: "Username / URL TikTok tidak valid", invalid_source: "Source tidak dikenal" };
          throw new Error(why[data.error] || "Gagal (" + res.status + ")");
        }
        render(data.tiktok);
      });
    }).catch(function (err) {
      if (err.message === "forbidden") return;
      c.msg.textContent = err.message;
      c.msg.classList.add("err");
    }).then(function () { c.start.disabled = c.stop.disabled = false; });
  }

  function downloadCsv(c) {
    c.csv.disabled = true;
    pv.api("/api/tiktok.csv?source=" + encodeURIComponent(c.source)).then(function (res) {
      if (res.status === 404) { alert("Belum ada data monitoring untuk " + c.source + "."); return null; }
      if (!res.ok) throw new Error("http " + res.status);
      var m = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
      return res.blob().then(function (blob) { return { blob: blob, name: m ? m[1] : "tiktok.csv" }; });
    }).then(function (file) {
      if (!file) return;
      var url = URL.createObjectURL(file.blob);
      var a = document.createElement("a");
      a.href = url;
      a.download = file.name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    }).catch(function (err) {
      if (err.message !== "forbidden") alert("Export CSV gagal.");
    }).then(function () { c.csv.disabled = false; });
  }

  window.PeakTikTok = {
    refresh: function () { Promise.resolve(pollState()).then(pollHistory); }
  };
  pv.every(STATE_MS, pollState);
  pv.every(HISTORY_MS, pollHistory);
})();
