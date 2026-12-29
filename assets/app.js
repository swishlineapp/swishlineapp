(function () {
  const root = document.body.dataset.root || "";
  const $ = id => document.getElementById(id);
  const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                  set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
  const signedIn = () => { try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (/^sb-.*-auth-token$/.test(k) && localStorage.getItem(k)) return true; } } catch (e) {} return false; };
  function flash(msg) {
    let el = document.getElementById("flash");
    if (!el) { el = document.createElement("div"); el.id = "flash"; el.className = "flash"; el.setAttribute("role", "status"); document.body.appendChild(el); }
    el.textContent = msg; el.classList.add("on"); clearTimeout(flash.t); flash.t = setTimeout(() => el.classList.remove("on"), 2200);
  }

  /* ---- join card for visitors: from their 2nd page, or after 30 s on the first; closing hides it 3 days ---- */
  if (!signedIn() && !/\/account\//.test(location.pathname) && document.body.dataset.sb) {
    const n = (parseInt(store.get("sl-pv"), 10) || 0) + 1; store.set("sl-pv", String(n));
    const off = parseInt(store.get("sl-nudge-off"), 10) || 0;
    if (Date.now() > off) {
      const show = () => {
        if (document.querySelector(".nudge")) return;
        const card = document.createElement("aside");
        card.className = "nudge";
        card.innerHTML = `<div><b>Track your lines, free</b><span>Save any line to your board and we'll mark it ✓ or ✗ after the game. The first 100 members get a founding badge.</span></div><a class="pbtn pri" href="${document.body.dataset.root}account/">Join free</a><button type="button" class="nudge-x" aria-label="Not now">×</button>`;
        document.body.appendChild(card);
        requestAnimationFrame(() => setTimeout(() => card.classList.add("on"), 60));
        card.querySelector(".nudge-x").onclick = () => { card.remove(); store.set("sl-nudge-off", String(Date.now() + 3 * 864e5)); };
      };
      if (n >= 2) setTimeout(show, 1500); else setTimeout(show, 30000);
    }
  }

  /* ---- welcome strip for first-time visitors ---- */
  const hello = $("hello");
  if (hello && !store.get("sl-hello") && !signedIn()) {
    hello.hidden = false;
    $("hello-x").onclick = () => { hello.hidden = true; store.set("sl-hello", "1"); };
    $("hello-search").onclick = () => { const q = $("q"); if (q) { window.scrollTo({ top: 0, behavior: "smooth" }); q.focus(); } };
  }
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* ---- times in the visitor's own timezone ---- */
  document.querySelectorAll("time[data-t]").forEach(el => {
    const d = new Date(el.dataset.t);
    if (!el.dataset.t || isNaN(d)) return;
    const f = el.dataset.fmt;
    const T = { hour: "numeric", minute: "2-digit", hour12: true };
    el.textContent = f === "full"
      ? d.toLocaleString("en-US", { month: "short", day: "numeric", ...T })
      : f === "time"
        ? d.toLocaleTimeString("en-US", T)
        : d.toLocaleString("en-US", { weekday: "short", ...T }).replace(",", "");
  });
  document.querySelectorAll("[data-date]").forEach(el => {
    if (!el.dataset.date) return;
    const d = new Date(el.dataset.date + "T12:00:00");
    if (!isNaN(d)) el.textContent = d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  });

  /* ---- light / dark ---- */
  const themeBtn = $("theme");
  if (themeBtn) themeBtn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("sl-theme", next); } catch (e) {}
  });

  /* ---- search (header box, and the big box on the homepage) ---- */
  let index = null;
  const norm = s => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  async function loadIndex() {
    if (index) return index;
    try { index = (await (await fetch(root + "data/players.json")).json()).players || []; }
    catch { index = []; }
    return index;
  }
  const q = $("q");
  [[q, $("results")], [$("q2"), $("results2")]].forEach(([q, box]) => { if (q && box) attachSearch(q, box); });
  function attachSearch(q, box) {
  const sbox = q.closest(".search, .bigsearch");
  let sel = -1;
  const showBox = on => { box.style.display = on ? "block" : "none"; if (sbox) sbox.classList.toggle("open", on); };
  async function search() {
    const term = norm(q.value.trim());
    if (term.length < 2) { showBox(false); return; }
    const list = (await loadIndex()).filter(p => norm(p.name).includes(term)).slice(0, 8);
    sel = -1;
    box.innerHTML = list.length
      ? list.map(p => `<a href="${root}players/${p.slug}/"><span>${esc(p.name)}</span><span class="muted">${esc(p.team)} · ${p.pts} ppg</span></a>`).join("")
      : `<a><span class="muted">No player found</span></a>`;
    showBox(true);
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
    document.addEventListener("click", e => { if (!sbox || !sbox.contains(e.target)) showBox(false); });
    /* Phones: a tap on a result must not first take focus from the box (that closes it under the finger),
       so keep focus where it is and go to the player when the finger lifts. */
    let down = null;
    box.addEventListener("mousedown", e => e.preventDefault());
    box.addEventListener("pointerdown", e => { down = { x: e.clientX, y: e.clientY }; });
    box.addEventListener("pointerup", e => {
      const link = e.target.closest("a[href]");
      if (!link || !down || Math.abs(e.clientX - down.x) > 10 || Math.abs(e.clientY - down.y) > 10) return;
      down = null; location.href = link.href;
    });
    document.addEventListener("keydown", e => {
      if (q.id === "q" && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); q.focus(); }
      if (e.key === "Escape") { showBox(false); q.blur(); }
    });
  }
  }

  /* ---- sortable tables (box scores): tap a column header; tap again to flip ---- */
  document.querySelectorAll("table.sortable").forEach(tbl => {
    const ths = [...tbl.querySelectorAll("thead th")], body = tbl.tBodies[0];
    if (!body || body.rows.length < 2) return;
    ths.forEach((th, col) => {
      th.classList.add("sth"); th.tabIndex = 0; th.setAttribute("role", "button");
      th.title = col === 0 ? "Sort by name" : `Sort by ${th.textContent}`;
      const go = () => {
        const dir = th.dataset.dir === "desc" ? "asc" : th.dataset.dir === "asc" ? "desc" : (col === 0 ? "asc" : "desc");
        ths.forEach(h => { delete h.dataset.dir; h.removeAttribute("aria-sort"); });
        th.dataset.dir = dir; th.setAttribute("aria-sort", dir === "asc" ? "ascending" : "descending");
        const key = tr => { const c = tr.cells[col]; if (!c) return 0; const s = (col === 0 ? (c.querySelector("a") || c) : c).textContent.trim();
          return col === 0 ? s.toLowerCase() : (parseFloat(s) || 0); };
        const rows = [...body.rows].filter(r => r.cells.length > 1);
        rows.sort((a, b) => { const x = key(a), y = key(b); const d = col === 0 ? x.localeCompare(y) : x < y ? -1 : x > y ? 1 : 0; return dir === "asc" ? d : -d; });
        rows.forEach(r => body.appendChild(r));
      };
      th.addEventListener("click", go);
      th.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
  });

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
      // balldontlie's clock often already starts with the quarter ("Q1 5:32"), so drop it before adding ours
      const c = String(g.clock || "").replace(/^\s*(Q\d|\d*\s*OT\d*|\d(st|nd|rd|th)\s*(Qtr|Quarter)?)\s*/i, "").trim();
      return qtr(g.period) + (/^\d{1,2}:\d{2}(\.\d)?$/.test(c) ? " " + c : "");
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
        if (/^sb-.*-auth-token$/.test(k) && localStorage.getItem(k)) {
          (a.querySelector("span") || a).textContent = "Profile"; a.setAttribute("aria-label", "My profile"); a.classList.add("in");
          // signed in: the button opens the member's own profile page (settings are one tap away from there)
          const h = localStorage.getItem("sl-handle");
          // members still on a default "user1234" name go to the account page, which asks them to pick one
          if (h && /^[a-z0-9_]{3,20}$/.test(h) && !/^user\d+$/.test(h)) a.href = (document.body.dataset.root || "/") + "u/" + h;
          break;
        }
      }
    } catch (e) {}
  })();

  /* ---- short search placeholder on phones ---- */
  (function () { const q = $("q"); if (q && window.innerWidth < 720) q.placeholder = window.innerWidth < 420 ? "" : "Search"; })();

  /* ---- live injury tags: refresh from the latest report (cached 5 minutes on the server) ---- */
  (function () {
    const slots = document.querySelectorAll(".injslot[data-pid]");
    if (!slots.length) return;
    const SHORT = { out: "OUT", doubtful: "DOUBTFUL", questionable: "QUESTIONABLE", probable: "PROBABLE", "day-to-day": "DAY-TO-DAY", "day to day": "DAY-TO-DAY" };
    const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
    function pill(st, ret, long) {
      if (!st) return "";
      const label = SHORT[st.toLowerCase()] || st.toUpperCase();
      const day = /^\d{4}-\d{2}-\d{2}/.test(ret || "") ? new Date(ret.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" }) : ret;
      const extra = long && ret && label === "OUT" ? " · back " + esc(day) : "";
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
  const nChart = () => (window.innerWidth < 360 ? 8 : window.innerWidth < 560 ? 10 : 20);
  const C = { date: 0, opp: 1, home: 2, min: 3, pts: 4, reb: 5, ast: 6, fg3m: 7, stl: 8, blk: 9, slug: 10, tov: 11, win: 12 };
  const MARKETS = { pts: "POINTS", reb: "REBOUNDS", ast: "ASSISTS", fg3m: "3-POINTERS", pra: "PTS+REB+AST", stl: "STEALS", blk: "BLOCKS", tov: "TURNOVERS",
                    dd: "DOUBLE-DOUBLE", td: "TRIPLE-DOUBLE", pr: "PTS+REB", pa: "PTS+AST", ra: "REB+AST", sb: "STL+BLK" };
  const MAIN = ["pts", "reb", "ast", "fg3m", "pra", "stl", "blk", "tov", "dd", "td"];   // always shown; the rest sit behind "More"
  const COMBO = { pra: [C.pts, C.reb, C.ast], pr: [C.pts, C.reb], pa: [C.pts, C.ast], ra: [C.reb, C.ast], sb: [C.stl, C.blk] };
  const SAVEABLE = new Set(["pts", "reb", "ast", "fg3m", "pra", "stl", "blk", "sb", "pr", "pa", "ra", "tov"]);
  let moreOpen = false;
  const YESNO = { dd: 1.5, td: 2.5 };   // value = stats in double figures; DD = 2+, TD = 3+
  let market = "pts";
  const tens = g => [C.pts, C.reb, C.ast, C.stl, C.blk].filter(i => (g[i] || 0) >= 10).length;
  const valsAll = m => P.log.map(g => m in YESNO ? tens(g) : COMBO[m] ? COMBO[m].reduce((s, i) => s + (g[i] || 0), 0) : (g[C[m]] || 0));
  /* ---- filters: home/away, opponent, won/lost, back-to-back / rested, minutes played ---- */
  const F = { loc: "", opp: "", res: "", rest: "", min: 0 };
  const nextOpp = (P.vs || "").split(" ").pop();
  const dayGap = i => { const a = P.log[i], b = P.log[i + 1]; return b ? Math.round((new Date(a[C.date]) - new Date(b[C.date])) / 864e5) : 9; };
  const keep = () => P.log.map((g, i) =>
    (!F.loc || (F.loc === "home") === !!g[C.home]) &&
    (!F.opp || g[C.opp] === F.opp) &&
    (!F.res || (F.res === "w" ? g[C.win] === 1 : g[C.win] === 0)) &&
    (!F.rest || (F.rest === "b2b" ? dayGap(i) === 1 : dayGap(i) >= 2)) &&
    (!F.min || g[C.min] >= F.min));
  const vals = m => { const k = keep(); return valsAll(m).filter((_, i) => k[i]); };
  const logF = () => { const k = keep(); return P.log.filter((_, i) => k[i]); };
  const anyF = () => !!(F.loc || F.opp || F.res || F.rest || F.min);
  const defLine = m => { if (m in YESNO) return YESNO[m]; const v = vals(m).slice(0, 10); const a = v.reduce((x, y) => x + y, 0) / Math.max(v.length, 1); return Math.max(0.5, Math.floor(a) + 0.5); };
  let side = "o";   /* "o" = over, "u" = under (not for double/triple-doubles) */
  const under = () => side === "u" && !(market in YESNO);
  const clears = (x, line) => (under() ? x < line : x > line);
  const hits = (v, line, n) => { const s = n ? v.slice(0, n) : v; return [s.filter(x => clears(x, line)).length, s.length]; };
  const ordinal = n => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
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
    const p = Math.min(Math.max(nbTail(P.est[m][0], P.est[m][1], t), 1e-6), 1 - 1e-6);
    const z = P.cal[0] * Math.log(p / (1 - p)) + P.cal[1];
    const over = 100 / (1 + Math.exp(-z)), v = under() ? 100 - over : over;
    const txt = v < 0.5 ? "<1%" : v > 99.5 ? ">99%" : Math.round(v) + "%";
    return { pct: Math.round(v), txt, t, under: under() };
  }

  function chips() {
    const show = Object.keys(MARKETS).filter(k => moreOpen || MAIN.includes(k) || k === market);
    $("pchips").innerHTML = show.map(k => `<button class="${k === market ? "on" : ""}" data-k="${k}">${MARKETS[k]}</button>`).join("") +
      `<button class="more" data-more="1">${moreOpen ? "Less ▴" : "More ▾"}</button>`;
  }
  $("pchips").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.more) { moreOpen = !moreOpen; chips(); return; }
    market = b.dataset.k; lineEl.value = defLine(market); chips(); render();
  });

  function matrix() {
    $("matrix").innerHTML = Object.entries(MARKETS).filter(([k]) => MAIN.includes(k) || k === market).map(([k, v]) => {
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
      ? `Last ${nChart()} games, oldest on the left. Bars = how many of PTS, REB, AST, STL, BLK reached 10+. Green = ${MARKETS[market].toLowerCase()}, red = no. Tap a bar for the box score.`
      : `Last ${nChart()} ${anyF() ? "matching " : ""}games, oldest on the left, with minutes played under each. Green = ${under() ? "stayed under" : "cleared"} the line, red = ${under() ? "went over" : "fell short"}. Striped = far fewer minutes than usual. Tap a bar for the box score.`;
    const line = parseFloat(lineEl.value) || 0, v = vals(market), vAll = valsAll(market), LG = logF();
    paintFilters(LG.length);
    matrix();
    const est = market in YESNO ? null : estimate(market, line), estEl = $("est");
    if (estEl) {
      estEl.hidden = !est;
      if (est) {
        const c = est.pct >= 70 ? "hi" : est.pct >= 55 ? "mid" : "lo";
        estEl.innerHTML = `<div class="est-n ${c}">${est.txt}</div><div><b>swishline estimate</b><span>Chance of ${est.under ? `${est.t - 1} or fewer` : `${est.t}+`} ${MARKETS[market].toLowerCase()} tonight ${P.vs}</span>${P.est.out ? `<span class="est-out">Includes more minutes with ${P.est.out.map(esc).join(", ")} out</span>` : ""}</div><a href="${document.body.dataset.root}about/#estimate">How it works</a>`;
      }
    }
    $("rates").innerHTML = [["Last 5", 5], ["Last 10", 10], ["Last 20", 20], ["Season", 0]].map(([k, n]) => {
      const hn = hits(v, line, n);
      return `<div class="rc ${cls(hn)}"><span>${k}</span><b class="${cls(hn)}">${pct(hn)}%</b><small>${hn[0]} of ${hn[1]}</small></div>`;
    }).join("");
    /* matchup: what tonight's opponent allows to his position */
    const mup = $("mup"), ms = P.mu && P.mu.s[market];
    if (mup) {
      mup.hidden = !ms;
      if (ms) {
        const [val, rk] = ms, n = P.mu.n, tag = rk <= 10 ? "soft" : rk > n - 10 ? "tough" : "mid";
        const word = rk <= n / 2 ? `${ordinal(rk)} most` : `${ordinal(n + 1 - rk)} fewest`;
        mup.innerHTML = `<span class="rk ${tag}">${rk}</span><span><b>Matchup:</b> ${esc(P.mu.opp)} gives up the ${word} ${MARKETS[market].toLowerCase()} to ${esc(P.mu.pos)} <small>(${val} a game, all ${esc(P.mu.pos)} combined)</small></span>`;
      }
    }
    /* head-to-head: every game against tonight's opponent this season, for the chosen stat */
    const h2 = $("h2h");
    if (h2) {
      const idx = P.log.map((g, i) => i).filter(i => nextOpp && P.log[i][C.opp] === nextOpp && P.log[i][C.min] > 0);
      h2.hidden = !idx.length;
      if (idx.length) {
        const cells = idx.slice(0, 6).map(i => {
          const x = vAll[i], ok = market in YESNO ? x >= YESNO[market] : clears(x, line);
          return `<i class="${ok ? "y" : "n"}" title="${esc(P.log[i][C.date])}">${market in YESNO ? (ok ? "✓" : "✗") : x}</i>`;
        }).join("");
        const hitN = idx.filter(i => market in YESNO ? vAll[i] >= YESNO[market] : clears(vAll[i], line)).length;
        h2.innerHTML = `<span><b>vs ${esc(nextOpp)} this season:</b> ${hitN} of ${idx.length}</span><span class="h2h-c">${cells}</span>`;
      }
    }
    /* without-teammate splits: games this season when tonight's absent teammate didn't play */
    const wo = $("wo");
    if (wo) {
      const rows = (P.wo || []).map(w => {
        const ds = new Set(w.d), sub = vAll.filter((_, i) => ds.has(P.log[i][C.date]));
        if (!sub.length) return `<div class="wo-r"><span>Without <b>${esc(w.n)}</b></span><small class="muted">No games without him this season</small></div>`;
        const hn = hits(sub, line, 0), avg = (sub.reduce((x, y) => x + y, 0) / sub.length).toFixed(1);
        const what = market in YESNO ? MARKETS[market].toLowerCase() : `avg ${avg}`;
        return `<div class="wo-r"><span>Without <b>${esc(w.n)}</b> <small class="muted">(out tonight)</small></span><span><b class="${cls(hn)}">${hn[0]} of ${hn[1]}</b> <small class="muted">${what}${w.u ? ` · usage ${w.u}%` : ""}${sub.length < 4 ? " · small sample" : ""}</small></span></div>`;
      });
      wo.hidden = !rows.length;
      wo.innerHTML = rows.length ? `<div class="wo-h">This season without a teammate who is out tonight</div>${rows.join("")}` : "";
    }
    const N = nChart(), games = LG.slice(0, N).reverse(), gv = v.slice(0, N).reverse();
    const played = P.log.filter(g => g[C.min] > 0), avgMin = played.reduce((x, g) => x + g[C.min], 0) / (played.length || 1);
    const max = Math.max(line * 1.25, ...gv, 1);
    const root = document.body.dataset.root || "../../";
    $("chart").innerHTML = games.map((g, i) => {
      const tag = g[C.slug] ? "a" : "div", href = g[C.slug] ? ` href="${root}games/${esc(g[C.slug])}/"` : "";
      return `<${tag} class="col"${href} title="${esc(g[C.date])} ${g[C.home] ? "vs" : "@"} ${esc(g[C.opp])}: ${gv[i]}">
        <span class="v">${gv[i]}</span>
        <div class="b ${clears(gv[i], line) ? "hit" : ""} ${g[C.min] < 0.7 * avgMin ? "low" : ""}" data-v="${gv[i]}"></div>
        <span class="o"><i>${g[C.home] ? "vs" : "@"}</i>${esc(g[C.opp])}<em class="${g[C.min] < 0.7 * avgMin ? "lowm" : ""}">${Math.round(g[C.min])}m</em></span>
      </${tag}>`;
    }).join("") + `<div class="lm"><span>${line}</span></div>`;
    /* place the line from where the bars really start (measured), so it always matches the bar heights */
    /* size bars and the line from the space the chart really has (room above for the value labels) */
    const chartEl = $("chart"), cs = getComputedStyle(chartEl), lm = chartEl.querySelector(".lm");
    const inner = (chartEl.clientHeight || 200) - parseFloat(cs.paddingTop || 0) - parseFloat(cs.paddingBottom || 0);
    const h = Math.max(60, inner - 24);
    chartEl.querySelectorAll(".col .b").forEach(b => { b.style.height = (Number(b.dataset.v) / max) * h + "px"; });
    // place the line using the tallest bar as a ruler (its real drawn height), so a 16 is always visibly above 15.5
    // and a 15 visibly below it. The dashed border is 2px, so its middle is 1px above the element's bottom edge.
    const bars = [...chartEl.querySelectorAll(".col .b")];
    const ruler = bars.reduce((a, b) => (Number(b.dataset.v) > Number(a ? a.dataset.v : -1) ? b : a), null);
    const cr = chartEl.getBoundingClientRect();
    if (ruler && Number(ruler.dataset.v) > 0 && chartEl.offsetHeight) {
      const rr = ruler.getBoundingClientRect(), perUnit = rr.height / Number(ruler.dataset.v);
      const inBottom = cr.bottom - (parseFloat(cs.borderBottomWidth) || 0);   // "bottom:" is measured inside the chart's border
      lm.style.bottom = (inBottom - rr.bottom + line * perUnit - 1) + "px";
    } else {
      lm.style.bottom = ((parseFloat(cs.paddingBottom) || 0) + (line / max) * h - 1) + "px";
    }
    document.querySelectorAll("#matrix tr").forEach(tr => tr.classList.toggle("on", tr.dataset.k === market));
    const sv = $("saveln");
    if (sv) sv.hidden = !SAVEABLE.has(market) || !P.gd;
    window.slProp = { slug: P.slug, m: market, l: line, s: under() ? "u" : "o", gd: P.gd, name: P.name, label: MARKETS[market] };
    window.dispatchEvent(new Event("sl-prop"));
  }
  function paintFilters(n) {
    const el = $("filt"); if (!el) return;
    const chip = (key, val, label) => `<button type="button" class="${F[key] === val ? "on" : ""}" data-f="${key}" data-v="${val}">${label}</button>`;
    const opps = [...new Set(P.log.map(g => g[C.opp]))].sort();
    const hasRes = P.log.some(g => g[C.win] === 0 || g[C.win] === 1);
    const oppSel = `<label class="filt-s${F.opp ? " on" : ""}"><span>Opponent</span><select data-sel="opp" aria-label="Opponent">` +
      `<option value="">Any</option>${nextOpp && opps.includes(nextOpp) ? `<option value="${esc(nextOpp)}"${F.opp === nextOpp ? " selected" : ""}>${esc(nextOpp)} (next)</option>` : ""}` +
      opps.filter(o => o !== nextOpp).map(o => `<option value="${esc(o)}"${F.opp === o ? " selected" : ""}>${esc(o)}</option>`).join("") + `</select></label>`;
    const minSel = `<label class="filt-s${F.min ? " on" : ""}"><span>Minutes</span><select data-sel="min" aria-label="Minutes played">` +
      [0, 20, 25, 30, 35].map(m => `<option value="${m}"${F.min === m ? " selected" : ""}>${m ? m + "+" : "Any"}</option>`).join("") + `</select></label>`;
    const on = [F.loc && (F.loc === "home" ? "home" : "away"), F.opp && "vs " + F.opp, F.res && (F.res === "w" ? "wins" : "losses"),
                F.rest && (F.rest === "b2b" ? "back-to-backs" : "2+ days rest"), F.min && F.min + "+ min"].filter(Boolean);
    el.innerHTML = `<div class="filt-c">${chip("loc", "home", "Home")}${chip("loc", "away", "Away")}${oppSel}${minSel}` +
      `${hasRes ? chip("res", "w", "Won") + chip("res", "l", "Lost") : ""}${chip("rest", "b2b", "Back-to-back")}${chip("rest", "rest", "Rested")}</div>` +
      (anyF() ? `<div class="filt-n">Only ${on.map(esc).join(" · ")}: <b>${n} game${n === 1 ? "" : "s"}</b> <button type="button" data-clear="1">Clear</button></div>` : "");
  }
  const filtEl = $("filt");
  if (filtEl) {
    filtEl.addEventListener("click", e => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.clear) { F.loc = ""; F.opp = ""; F.res = ""; F.rest = ""; F.min = 0; }
      else { const k = b.dataset.f, val = b.dataset.v; F[k] = F[k] === val ? "" : val; }
      render();
    });
    filtEl.addEventListener("change", e => {
      const sel = e.target.closest("select"); if (!sel) return;
      if (sel.dataset.sel === "opp") F.opp = sel.value;
      if (sel.dataset.sel === "min") F.min = parseInt(sel.value, 10) || 0;
      render();
    });
  }
  lineEl.addEventListener("input", render);
  let lastN = nChart();
  addEventListener("resize", () => { if (nChart() !== lastN) { lastN = nChart(); render(); } });
  const sideBtn = $("side");
  const paintSide = () => { if (sideBtn) { sideBtn.textContent = side === "u" ? "Under" : "Over"; sideBtn.classList.toggle("u", side === "u"); } };
  if (sideBtn) sideBtn.onclick = () => { side = side === "u" ? "o" : "u"; paintSide(); touched = true; render(); syncUrl(); };
  $("minus").onclick = () => { lineEl.value = Math.max(0.5, (parseFloat(lineEl.value) || 0) - 1); render(); };
  $("plus").onclick = () => { lineEl.value = (parseFloat(lineEl.value) || 0) + 1; render(); };

  /* ---- shareable props: ?m=pts&l=24.5 ---- */
  const qs = new URLSearchParams(location.search);
  const okLine = x => Number.isFinite(x) && x > 0 && x < 200;
  let touched = false;
  if (qs.get("m") in MARKETS) market = qs.get("m");
  if (qs.get("s") === "u") side = "u";
  paintSide();
  lineEl.value = okLine(parseFloat(qs.get("l"))) && !(market in YESNO) ? parseFloat(qs.get("l")) : defLine(market);
  const propUrl = () => {
    const u = new URL(location.href.split("#")[0]); u.search = "";
    u.searchParams.set("m", market); if (!(market in YESNO)) { u.searchParams.set("l", lineEl.value); if (side === "u") u.searchParams.set("s", "u"); }
    return u.toString();
  };
  const syncUrl = () => { if (touched) try { history.replaceState(null, "", propUrl()); } catch (e) {} };
  ["input", "click"].forEach(ev => document.addEventListener(ev, e => {
    if (e.target.closest && e.target.closest("#pchips, #matrix, .linebox")) { touched = true; setTimeout(syncUrl, 0); }
  }, true));
  const shareBtn = $("share");
  if (shareBtn) shareBtn.onclick = async () => {
    const line = parseFloat(lineEl.value) || 0, hn = hits(valsAll(market), market in YESNO ? YESNO[market] : line, 10);
    const what = market in YESNO ? MARKETS[market].toLowerCase() : under() ? `under ${line} ${MARKETS[market].toLowerCase()}` : `${Math.floor(line) + 1}+ ${MARKETS[market].toLowerCase()}`;
    const text = `${P.name}, ${what}: ${hn[0]} of his last ${hn[1]} games`;
    const url = propUrl();
    if (navigator.share) { try { await navigator.share({ title: "swishline", text, url }); return; } catch (e) { if (e && e.name === "AbortError") return; } }
    try { await navigator.clipboard.writeText(text + " " + url); flash("Link copied"); } catch (e) { prompt("Copy this link:", url); }
  };

  chips(); matrix(); render();
})();
