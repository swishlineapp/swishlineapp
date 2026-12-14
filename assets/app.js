(function () {
  const root = document.body.dataset.root || "";
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* ---- times in the visitor's own timezone ---- */
  document.querySelectorAll("time[data-t]").forEach(el => {
    const d = new Date(el.dataset.t);
    if (!el.dataset.t || isNaN(d)) return;
    const f = el.dataset.fmt;
    el.textContent = f === "full"
      ? d.toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
      : f === "time"
        ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
        : d.toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  });
  document.querySelectorAll("[data-date]").forEach(el => {
    if (!el.dataset.date) return;
    const d = new Date(el.dataset.date + "T12:00:00");
    if (!isNaN(d)) el.textContent = d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
  });

  /* ---- light / dark ---- */
  const themeBtn = $("theme");
  if (themeBtn) themeBtn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("sl-theme", next); } catch (e) {}
  });

  /* ---- search ---- */
  const q = $("q"), box = $("results");
  let index = null, sel = -1;
  const norm = s => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  async function loadIndex() {
    if (index) return index;
    try { index = (await (await fetch(root + "data/players.json")).json()).players || []; }
    catch { index = []; }
    return index;
  }
  async function search() {
    const term = norm(q.value.trim());
    if (term.length < 2) { box.style.display = "none"; return; }
    const list = (await loadIndex()).filter(p => norm(p.name).includes(term)).slice(0, 8);
    sel = -1;
    box.innerHTML = list.length
      ? list.map(p => `<a href="${root}players/${p.slug}/"><span>${esc(p.name)}</span><span class="muted">${esc(p.team)} · ${p.pts} ppg</span></a>`).join("")
      : `<a><span class="muted">No player found</span></a>`;
    box.style.display = "block";
  }
  if (q) {
    q.addEventListener("focus", loadIndex);
    q.addEventListener("input", search);
    q.addEventListener("keydown", e => {
      const items = [...box.querySelectorAll("a[href]")];
      if (!items.length) return;
      if (e.key === "ArrowDown") sel = Math.min(sel + 1, items.length - 1);
      else if (e.key === "ArrowUp") sel = Math.max(sel - 1, 0);
      else if (e.key === "Enter") { location.href = (items[sel] || items[0]).href; return; }
      else return;
      e.preventDefault();
      items.forEach((a, i) => a.classList.toggle("sel", i === sel));
    });
    document.addEventListener("click", e => { if (!e.target.closest(".search")) box.style.display = "none"; });
    document.addEventListener("keydown", e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); q.focus(); }
      if (e.key === "Escape") { box.style.display = "none"; q.blur(); }
    });
  }

  /* ---- trends filter ---- */
  const tchips = $("tchips");
  if (tchips) tchips.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    tchips.querySelectorAll("button").forEach(c => c.classList.toggle("on", c === b));
    document.querySelectorAll("tbody.ttb tr").forEach(tr => {
      tr.style.display = b.dataset.k === "all" || tr.dataset.m === b.dataset.k ? "" : "none";
    });
  });

  /* ---- games bar: scrolls by itself, stops while you hover, focus or drag it ---- */
  (function () {
    const box = document.querySelector(".tk-in"), track = box && box.querySelector(".tk-track");
    if (!track) return;
    const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
    const fits = () => track.scrollWidth <= box.clientWidth + 4;
    if (reduce) { box.classList.add("static"); return; }
    if (fits()) {
      box.classList.add("static");
      const wake = () => { if (!fits()) { removeEventListener("resize", wake); box.classList.remove("static"); start(); } };
      addEventListener("resize", wake);
      return;
    }
    start();
    function start() {
    const orig = [...track.children];
    orig.forEach(n => {
      const c = n.cloneNode(true);
      c.classList.remove("first");
      c.setAttribute("aria-hidden", "true");
      c.querySelectorAll("a").forEach(a => a.tabIndex = -1);
      if (c.tagName === "A") c.tabIndex = -1;
      track.appendChild(c);
    });
    const firstClone = track.children[orig.length];
    let loop = 0, pos = 0, hover = false, holdUntil = 0, last = performance.now(), drag = null;
    const measure = () => { loop = firstClone.offsetLeft - orig[0].offsetLeft; };
    measure(); addEventListener("resize", measure);
    const SPEED = 30; // pixels per second
    function frame(t) {
      const dt = Math.min(t - last, 100) / 1000; last = t;
      if (!hover && !drag && t > holdUntil) pos += SPEED * dt;
      if (loop > 0) { pos %= loop; if (pos < 0) pos += loop; }
      track.style.transform = "translate3d(" + (-pos).toFixed(2) + "px,0,0)";
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
    box.addEventListener("mouseenter", () => { hover = true; });
    box.addEventListener("mouseleave", () => { hover = false; });
    box.addEventListener("focusin", () => { hover = true; });
    box.addEventListener("focusout", () => { hover = false; });
    box.addEventListener("pointerdown", e => { drag = { x: e.clientX, pos, moved: false }; });
    addEventListener("pointermove", e => {
      if (!drag) return;
      const dx = e.clientX - drag.x;
      if (Math.abs(dx) > 5) drag.moved = true;
      if (drag.moved) pos = drag.pos - dx;
    });
    const end = () => {
      if (!drag) return;
      if (drag.moved) box.addEventListener("click", ev => { ev.preventDefault(); ev.stopPropagation(); }, { capture: true, once: true });
      drag = null; holdUntil = performance.now() + 2500;
    };
    addEventListener("pointerup", end); addEventListener("pointercancel", end);
    box.addEventListener("dragstart", e => e.preventDefault());
    }
  })();

  /* ---- games page: team filter and date jump ---- */
  const gteam = $("gteam"), gday = $("gday");
  if (gteam) gteam.addEventListener("change", () => {
    const t = gteam.value; let any = false;
    document.querySelectorAll(".gday").forEach(sec => {
      let shown = 0;
      sec.querySelectorAll(".gcard").forEach(c => { const on = !t || c.dataset.teams.split(" ").includes(t); c.hidden = !on; if (on) shown++; });
      sec.hidden = !shown; if (shown) any = true;
    });
    $("gnone").hidden = any;
  });
  if (gday) gday.addEventListener("change", () => {
    const el = document.getElementById(gday.value);
    if (el) { el.hidden = false; el.scrollIntoView({ behavior: "smooth", block: "start" }); }
  });

  /* ---- live scores: ask /api/live every 30 s while tonight's games are on ---- */
  (function () {
    if (!document.querySelector("[data-live]")) return;
    const api = (document.body.dataset.root || "/") + "api/live";
    const qtr = (p) => p <= 4 ? "Q" + p : (p === 5 ? "OT" : "OT" + (p - 4));
    const label = (g) => {
      if (g.state === "final") return "Final" + (g.period > 4 ? (g.period === 5 ? "/OT" : "/" + (g.period - 4) + "OT") : "");
      if (/half/i.test(g.status)) return "Half";
      return qtr(g.period) + (g.clock ? " " + g.clock : "");
    };
    let timer = null;
    async function tick() {
      if (document.hidden) return;
      let data;
      try { const r = await fetch(api, { cache: "no-store" }); if (!r.ok) return; data = await r.json(); } catch (e) { return; }
      const byKey = {};
      (data.games || []).forEach(g => { byKey[g.key + "|" + g.date] = g; });
      let waiting = false;
      document.querySelectorAll("[data-live]").forEach(el => {
        const g = byKey[el.dataset.live + "|" + (el.dataset.day || "")];
        if (!g || g.state === "scheduled") { waiting = true; return; }
        const live = g.state !== "final";
        if (live) waiting = true;
        const aw = g.away_pts > g.home_pts, hw = g.home_pts > g.away_pts;
        if (el.classList.contains("mmid")) {
          el.innerHTML = `<span class="lv ${live ? "on" : ""}">${live ? '<i></i>LIVE · ' : ""}${label(g)}</span>
            <span class="lscore"><b class="${aw || live ? "" : "dim"}">${g.away_pts}</b><span>–</span><b class="${hw || live ? "" : "dim"}">${g.home_pts}</b></span>`;
          return;
        }
        const t = el.querySelector(".tk-t, .gtop");
        if (t) t.innerHTML = live ? `<span class="lv on"><i></i>${label(g)}</span>` : label(g);
        el.classList.toggle("is-live", live);
        el.classList.toggle("done", !live);
        el.querySelectorAll("[data-side]").forEach(row => {
          const away = row.dataset.side === "away", pts = away ? g.away_pts : g.home_pts;
          const win = away ? aw : hw;
          row.classList.toggle("w", !live && win);
          row.classList.toggle("l", !live && !win && el.classList.contains("gcard"));
          const v = row.querySelector("em, b");
          if (v) { const b = document.createElement("b"); b.textContent = pts; v.replaceWith(b); }
        });
      });
      if (!waiting && timer) { clearInterval(timer); timer = null; }
    }
    tick();
    timer = setInterval(tick, 30000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
  })();

  /* ---- header: "Account" instead of "Sign in" once someone is signed in ---- */
  (function () {
    const a = $("acct"); if (!a) return;
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (/^sb-.*-auth-token$/.test(k) && localStorage.getItem(k)) { (a.querySelector("span") || a).textContent = "Account"; a.setAttribute("aria-label", "Account"); a.classList.add("in"); break; }
      }
    } catch (e) {}
  })();

  /* ---- short search placeholder on phones ---- */
  (function () { const q = $("q"); if (q && window.innerWidth < 720) q.placeholder = "Search"; })();

  /* ---- live injury tags: refresh from the latest report (cached 5 minutes on the server) ---- */
  (function () {
    const slots = document.querySelectorAll(".injslot[data-pid]");
    if (!slots.length) return;
    const SHORT = { out: "OUT", doubtful: "DOUBTFUL", questionable: "QUESTIONABLE", probable: "PROBABLE", "day-to-day": "DAY-TO-DAY", "day to day": "DAY-TO-DAY" };
    const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
    function pill(st, ret, long) {
      if (!st) return "";
      const label = SHORT[st.toLowerCase()] || st.toUpperCase();
      const extra = long && ret && label === "OUT" ? " · back " + esc(ret) : "";
      return `<span class="inj ${label === "OUT" ? "out" : "q"}" title="Injury report: ${esc(st)}">${esc(label)}${extra}</span>`;
    }
    async function refresh() {
      let data;
      try { const r = await fetch((document.body.dataset.root || "/") + "api/injuries"); if (!r.ok) return; data = await r.json(); } catch (e) { return; }
      if (!data || !data.inj) return;
      slots.forEach(el => {
        const i = data.inj[el.dataset.pid];
        const html = i ? pill(i.s, i.r, el.dataset.long) : "";
        if (el.innerHTML !== html) el.innerHTML = html;
        const line = el.closest(".injline");
        if (line) line.hidden = !html;
      });
    }
    refresh();
    setInterval(() => { if (!document.hidden) refresh(); }, 5 * 60 * 1000);
  })();

  /* ---- streaks / near-the-line tabs ---- */
  const ttabs = $("ttabs");
  const showPane = t => {
    ttabs.querySelectorAll("button").forEach(x => x.classList.toggle("on", x.dataset.t === t));
    document.querySelectorAll(".tpane").forEach(p => p.hidden = p.dataset.t !== t);
  };
  if (ttabs) {
    ttabs.addEventListener("click", e => { const b = e.target.closest("button"); if (b) showPane(b.dataset.t); });
    if (location.hash === "#near") showPane("near");
  }

  /* ---- yesterday / tonight tabs ---- */
  const gtabs = $("gtabs");
  if (gtabs) gtabs.addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    gtabs.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
    document.querySelectorAll(".glist").forEach(l => l.hidden = l.dataset.t !== b.dataset.t);
  });

  /* ---- player page ---- */
  const pdata = $("pdata");
  if (!pdata) return;
  const P = JSON.parse(pdata.textContent);
  const C = { date: 0, opp: 1, home: 2, min: 3, pts: 4, reb: 5, ast: 6, fg3m: 7, stl: 8, blk: 9 };
  const MARKETS = { pts: "POINTS", reb: "REBOUNDS", ast: "ASSISTS", fg3m: "3-POINTERS", pra: "PTS+REB+AST", dd: "DOUBLE-DOUBLE", td: "TRIPLE-DOUBLE" };
  const YESNO = { dd: 1.5, td: 2.5 };   // value = stats in double figures; DD = 2+, TD = 3+
  let market = "pts";
  const tens = g => [C.pts, C.reb, C.ast, C.stl, C.blk].filter(i => (g[i] || 0) >= 10).length;
  const vals = m => P.log.map(g => m in YESNO ? tens(g) : m === "pra" ? g[C.pts] + g[C.reb] + g[C.ast] : g[C[m]]);
  const defLine = m => { if (m in YESNO) return YESNO[m]; const v = vals(m).slice(0, 10); const a = v.reduce((x, y) => x + y, 0) / Math.max(v.length, 1); return Math.max(0.5, Math.floor(a) + 0.5); };
  const hits = (v, line, n) => { const s = n ? v.slice(0, n) : v; return [s.filter(x => x > line).length, s.length]; };
  const cls = ([h, n]) => { const p = n ? 100 * h / n : 0; return p >= 80 ? "hi" : p >= 60 ? "mid" : "lo"; };
  const pct = ([h, n]) => n ? Math.round(100 * h / n) : 0;
  const lineEl = $("line");
  /* swishline estimate: same maths as the site build (negative binomial + calibration) */
  function nbTail(mu, v, t) {
    if (t <= 0) return 1;
    mu = Math.max(mu, 0.05);
    let p, cdf = 0;
    if (v <= mu * 1.0001) {
      p = Math.exp(-mu);
      for (let k = 0; k < t; k++) { cdf += p; p *= mu / (k + 1); }
    } else {
      const r = mu * mu / (v - mu), q = r / (r + mu);
      p = Math.exp(r * Math.log(q));
      for (let k = 0; k < t; k++) { cdf += p; p *= (k + r) / (k + 1) * (1 - q); }
    }
    return Math.min(1, Math.max(0, 1 - cdf));
  }
  function estimate(m, line) {
    if (!P.est || !P.est[m]) return null;
    const t = Math.floor(line) + 1;
    let p = Math.min(Math.max(nbTail(P.est[m][0], P.est[m][1], t), 0.01), 0.99);
    const z = P.cal[0] * Math.log(p / (1 - p)) + P.cal[1];
    return { pct: Math.round(100 / (1 + Math.exp(-z))), t };
  }

  function chips() {
    $("pchips").innerHTML = Object.entries(MARKETS).map(([k, v]) => `<button class="${k === market ? "on" : ""}" data-k="${k}">${v}</button>`).join("");
  }
  $("pchips").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    market = b.dataset.k; lineEl.value = defLine(market); chips(); render();
  });

  function matrix() {
    $("matrix").innerHTML = Object.entries(MARKETS).map(([k, v]) => {
      const l = defLine(k), x = vals(k);
      const cells = [5, 10, 20, 0].map(n => { const hn = hits(x, l, n); return `<td class="c"><span class="rate ${cls(hn)}">${hn[0]}/${hn[1]}</span></td>`; }).join("");
      return `<tr data-k="${k}" class="${k === market ? "on" : ""}"><td><b>${v}</b></td><td class="mono c">${k in YESNO ? "YES" : "o" + l}</td>${cells}</tr>`;
    }).join("");
  }
  $("matrix").addEventListener("click", e => {
    const tr = e.target.closest("tr"); if (!tr) return;
    market = tr.dataset.k; lineEl.value = defLine(market); chips(); render();
    $("pchips").scrollIntoView({ behavior: "smooth", block: "center" });
  });

  function render() {
    document.querySelector(".linebox").style.visibility = market in YESNO ? "hidden" : "";
    $("cnote").textContent = market in YESNO
      ? "Last 20 games, oldest on the left. Bars = how many of PTS, REB, AST, STL, BLK reached 10+. Green = " + MARKETS[market].toLowerCase() + "."
      : "Last 20 games, oldest on the left. Green = cleared the line.";
    const line = parseFloat(lineEl.value) || 0, v = vals(market);
    const est = market in YESNO ? null : estimate(market, line), estEl = $("est");
    if (estEl) {
      estEl.hidden = !est;
      if (est) {
        const c = est.pct >= 70 ? "hi" : est.pct >= 55 ? "mid" : "lo";
        estEl.innerHTML = `<div class="est-n ${c}">${est.pct}%</div><div><b>swishline estimate</b><span>Chance of ${est.t}+ ${MARKETS[market].toLowerCase()} tonight ${P.vs}</span></div><a href="${document.body.dataset.root}about/#estimate">How it works</a>`;
      }
    }
    $("rates").innerHTML = [["Last 5", 5], ["Last 10", 10], ["Last 20", 20], ["Season", 0]].map(([k, n]) => {
      const hn = hits(v, line, n);
      return `<div class="rc ${cls(hn)}"><span>${k}</span><b class="${cls(hn)}">${pct(hn)}%</b><small>${hn[0]} of ${hn[1]}</small></div>`;
    }).join("");
    const games = P.log.slice(0, 20).reverse(), gv = v.slice(0, 20).reverse();
    const max = Math.max(line * 1.25, ...gv, 1), h = 200 - 42;
    $("chart").innerHTML = games.map((g, i) => `
      <div class="col" title="${esc(g[C.date])} ${g[C.home] ? "vs" : "@"} ${esc(g[C.opp])}: ${gv[i]}">
        <span class="v">${gv[i]}</span>
        <div class="b ${gv[i] > line ? "hit" : ""}" style="height:${(gv[i] / max) * h}px"></div>
        <span class="o">${g[C.home] ? "" : "@"}${esc(g[C.opp])}</span>
      </div>`).join("") + `<div class="lm" style="bottom:${24 + (line / max) * h}px"><span>${line}</span></div>`;
    document.querySelectorAll("#matrix tr").forEach(tr => tr.classList.toggle("on", tr.dataset.k === market));
  }
  lineEl.addEventListener("input", render);
  $("minus").onclick = () => { lineEl.value = Math.max(0.5, (parseFloat(lineEl.value) || 0) - 1); render(); };
  $("plus").onclick = () => { lineEl.value = (parseFloat(lineEl.value) || 0) + 1; render(); };

  lineEl.value = defLine(market);
  chips(); matrix(); render();
})();
