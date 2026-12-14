/* swishline: compare two players (reads data/players.json and data/p/<slug>.json). */
(function () {
  const $ = id => document.getElementById(id);
  const root = document.body.dataset.root || "../";
  const COLS = { min: 3, pts: 4, reb: 5, ast: 6, fg3m: 7 };
  const LABEL = { min: "MIN", pts: "PTS", reb: "REB", ast: "AST", fg3m: "3PM", pra: "PRA" };
  const MK = { pts: "POINTS", reb: "REBOUNDS", ast: "ASSISTS", fg3m: "3-POINTERS", pra: "PTS+REB+AST" };
  const sel = { a: null, b: null };
  let index = null, win = 0, market = "pts", line = null;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  const val = (row, k) => k === "pra" ? row[4] + row[5] + row[6] : row[COLS[k]];
  const games = (p, n) => n ? p.log.slice(0, n) : p.log;
  const avg = (p, k, n) => { const g = games(p, n); return g.length ? g.reduce((s, r) => s + val(r, k), 0) / g.length : 0; };
  const median = arr => { const a = [...arr].sort((x, y) => x - y); return a.length ? a[Math.floor((a.length - 1) / 2)] : 0; };

  async function loadIndex() {
    if (index) return index;
    const r = await fetch(root + "data/players.json"); index = (await r.json()).players; return index;
  }
  async function loadPlayer(slug) {
    const r = await fetch(root + "data/p/" + encodeURIComponent(slug) + ".json");
    if (!r.ok) throw new Error("not found"); return r.json();
  }
  function card(p, side) {
    const num = p.num ? esc(p.num) : esc(p.n.split(" ").map(w => w[0]).join("").slice(0, 2));
    return `<div class="cc"><span class="av av-md jn" style="--tc:${p.c}">${num}</span>
      <div><a href="${root}players/${esc(p.s)}/"><b>${esc(p.n)}</b></a><small>${esc(p.t)}${p.pos ? " · " + esc(p.pos) : ""} · ${p.log.length} games${p.inj ? ' · <span class="inj ' + (/^out/i.test(p.inj) ? "out" : "q") + '">' + esc(p.inj.toUpperCase()) + "</span>" : ""}</small></div>
      <button class="cx" type="button" data-side="${side}" aria-label="Remove">×</button></div>`;
  }

  /* ---- pickers ---- */
  document.querySelectorAll(".cpick").forEach(box => {
    const side = box.dataset.side, input = box.querySelector(".cin"), res = box.querySelector(".results");
    let hits = [], cur = -1;
    const show = () => {
      res.innerHTML = hits.map((h, i) => `<a href="#" data-i="${i}" class="${i === cur ? "sel" : ""}"><b>${esc(h.name)}</b><span>${esc(h.team)}</span></a>`).join("");
      res.classList.toggle("open", hits.length > 0);
    };
    input.addEventListener("input", async () => {
      const q = input.value.trim().toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
      if (q.length < 2) { hits = []; show(); return; }
      const all = await loadIndex();
      hits = all.filter(p => p.name.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").includes(q)).slice(0, 7);
      cur = 0; show();
    });
    input.addEventListener("keydown", e => {
      if (e.key === "ArrowDown") { cur = Math.min(cur + 1, hits.length - 1); show(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { cur = Math.max(cur - 1, 0); show(); e.preventDefault(); }
      else if (e.key === "Enter" && hits[cur]) { e.preventDefault(); pick(side, hits[cur].slug); }
    });
    res.addEventListener("mousedown", e => {
      const a = e.target.closest("a"); if (!a) return; e.preventDefault(); pick(side, hits[+a.dataset.i].slug);
    });
    input.addEventListener("blur", () => setTimeout(() => res.classList.remove("open"), 150));
    box.querySelector(".ccard").addEventListener("click", e => {
      if (e.target.closest(".cx")) { sel[side] = null; box.classList.remove("has"); input.value = ""; input.focus(); render(); }
    });
  });

  async function pick(side, slug) {
    const box = document.querySelector(`.cpick[data-side="${side}"]`);
    try { sel[side] = await loadPlayer(slug); } catch (e) { return; }
    box.querySelector(".results").classList.remove("open");
    box.querySelector(".ccard").innerHTML = card(sel[side], side);
    box.classList.add("has");
    line = null; render();
  }

  /* ---- output ---- */
  function render() {
    const q = new URLSearchParams();
    if (sel.a) q.set("a", sel.a.s);
    if (sel.b) q.set("b", sel.b.s);
    history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : ""));
    const ok = sel.a && sel.b;
    $("cmp-out").hidden = !ok;
    if (!ok) return;
    const A = sel.a, B = sel.b;
    document.querySelectorAll(".ca").forEach(el => el.textContent = A.n.split(" ").slice(-1)[0]);
    document.querySelectorAll(".cb").forEach(el => el.textContent = B.n.split(" ").slice(-1)[0]);

    $("cavg").innerHTML = ["min", "pts", "reb", "ast", "fg3m", "pra"].map(k => {
      const a = avg(A, k, win), b = avg(B, k, win);
      const wa = a > b + 0.05, wb = b > a + 0.05;
      return `<tr><td class="c ${wa ? "win" : ""}">${a.toFixed(1)}</td><td class="c muted"><b>${LABEL[k]}</b></td><td class="c ${wb ? "win" : ""}">${b.toFixed(1)}</td></tr>`;
    }).join("") + `<tr><td class="c">${games(A, win).length}</td><td class="c muted"><b>GAMES</b></td><td class="c">${games(B, win).length}</td></tr>`;

    if (line === null) {
      const m = median([...A.log.slice(0, 15).map(r => val(r, market)), ...B.log.slice(0, 15).map(r => val(r, market))]);
      line = Math.max(1, Math.round(m));
    }
    $("cline").value = line;
    const rate = (p, n) => { const g = games(p, n); const h = g.filter(r => val(r, market) >= line).length; return [h, g.length]; };
    const cls = (h, t) => { const p = t ? 100 * h / t : 0; return p >= 80 ? "hi" : p >= 60 ? "mid" : "lo"; };
    $("crate").innerHTML = [[5, "Last 5"], [10, "Last 10"], [20, "Last 20"], [0, "Season"]].map(([n, l]) => {
      const [ha, ta] = rate(A, n), [hb, tb] = rate(B, n);
      return `<tr><td class="c"><span class="rate ${cls(ha, ta)}">${ha}/${ta}</span></td><td class="c muted"><b>${l}</b></td><td class="c"><span class="rate ${cls(hb, tb)}">${hb}/${tb}</span></td></tr>`;
    }).join("");
    const bx = p => p.log.slice(0, 10).reverse().map(r => { const v = val(r, market); return `<i class="${v >= line ? "y" : "n"}" title="${r[0]} ${r[2] ? "vs" : "@"} ${r[1]}">${v}</i>`; }).join("");
    $("cfa").textContent = `${A.n}: last 10, ${line}+ ${MK[market]}`;
    $("cfb").textContent = `${B.n}: last 10, ${line}+ ${MK[market]}`;
    $("cba").innerHTML = bx(A); $("cbb").innerHTML = bx(B);
  }

  $("cwin").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    $("cwin").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
    win = +b.dataset.w; render();
  });
  $("cmk").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    $("cmk").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
    market = b.dataset.k; line = null; render();
  });
  $("cline").addEventListener("input", () => { const v = parseFloat($("cline").value); if (!isNaN(v)) { line = v; render(); } });
  $("cminus").addEventListener("click", () => { line = Math.max(0, (line || 0) - 1); render(); });
  $("cplus").addEventListener("click", () => { line = (line || 0) + 1; render(); });

  /* ---- start from the URL (?a=slug&b=slug) ---- */
  const q = new URLSearchParams(location.search);
  (async () => {
    if (q.get("a")) await pick("a", q.get("a"));
    if (q.get("b")) await pick("b", q.get("b"));
    if (!q.get("a")) document.querySelector('.cpick[data-side="a"] .cin').focus();
    else if (!q.get("b")) document.querySelector('.cpick[data-side="b"] .cin').focus();
  })();
})();
