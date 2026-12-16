/* swishline members: follow players, "Your players" on the homepage, follows on the account page.
   Loads the Supabase library only for people who are signed in. */
(function () {
  const cfg = (document.body.dataset.sb || "").split("|");
  if (cfg.length !== 2 || !cfg[0]) return;
  const root = document.body.dataset.root || "/";
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const signedIn = (() => {
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (/^sb-.*-auth-token$/.test(k) && localStorage.getItem(k)) return true;
      }
    } catch (e) {}
    return false;
  })();
  const followBtn = document.querySelector(".pbtn.fol");
  const myp = document.getElementById("myp");
  const accFollows = document.getElementById("acc-follows");
  const saveBtn = document.getElementById("saveln");
  const board = document.getElementById("board");
  const accBoard = document.getElementById("acc-board");
  if (!followBtn && !myp && !accFollows && !saveBtn && !board && !accBoard) return;

  /* Not signed in: the Follow button asks them to join, then brings them back. */
  if (!signedIn && accFollows) {
    window.addEventListener("sl-member", start, { once: true });
    return;
  }
  if (!signedIn) {
    if (followBtn) followBtn.addEventListener("click", () => {
      try { localStorage.setItem("sl-after-login", location.pathname); } catch (e) {}
      location.href = root + "account/?follow=1";
    });
    /* Save line: remember what they wanted to save, ask them to join, save it when they come back. */
    if (saveBtn) saveBtn.addEventListener("click", () => {
      try {
        localStorage.setItem("sl-pending-save", JSON.stringify(window.slProp || {}));
        localStorage.setItem("sl-after-login", location.pathname);
      } catch (e) {}
      location.href = root + "account/?save=1";
    });
    return;
  }

  function loadLib() {
    if (window.supabase) return Promise.resolve();
    return new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = root + "assets/vendor/supabase.js"; s.onload = ok; s.onerror = fail;
      document.head.appendChild(s);
    });
  }

  start();
  async function start() {
    try { await loadLib(); } catch (e) { return; }
    const sb = window.supabase.createClient(cfg[0], cfg[1], { auth: { persistSession: true, flowType: "pkce" } });
    const { data: sess } = await sb.auth.getSession();
    const user = sess.session && sess.session.user;
    if (!user) return;
    const { data: rows } = await sb.from("follows").select("player_slug, created_at").order("created_at", { ascending: false });
    const followed = new Set((rows || []).map(r => r.player_slug));

    /* ---- player page: Follow / Following ---- */
    if (followBtn) {
      const slug = followBtn.dataset.slug;
      const paint = () => {
        const on = followed.has(slug);
        followBtn.classList.toggle("on", on);
        followBtn.textContent = on ? "★ Following" : "☆ Follow";
        followBtn.setAttribute("aria-pressed", on ? "true" : "false");
      };
      paint();
      followBtn.addEventListener("click", async () => {
        followBtn.disabled = true;
        if (followed.has(slug)) {
          const { error } = await sb.from("follows").delete().eq("player_slug", slug);
          if (!error) followed.delete(slug);
        } else {
          const { error } = await sb.from("follows").insert({ player_slug: slug });
          if (!error) followed.add(slug);
          else if (/50/.test(error.message)) alertBox("You can follow up to 50 players.");
        }
        followBtn.disabled = false; paint();
      });
    }

    function alertBox(text) {
      const n = document.createElement("div"); n.className = "toast"; n.textContent = text;
      document.body.appendChild(n); setTimeout(() => n.remove(), 3500);
    }

    async function players(slugs) {
      const out = await Promise.all(slugs.map(s => fetch(root + "data/p/" + encodeURIComponent(s) + ".json").then(r => r.ok ? r.json() : null).catch(() => null)));
      return out.filter(Boolean);
    }
    const avg = (p, i, n) => { const g = p.log.slice(0, n); return g.length ? (g.reduce((s, r) => s + r[i], 0) / g.length).toFixed(1) : "–"; };
    const when = iso => {
      const d = new Date(iso); if (isNaN(d)) return esc(iso);
      return d.toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit", hour12: true }).replace(",", "");
    };

    /* ---- saved lines: player-page button, board on the homepage and account page ---- */
    const COL = { pts: [4], reb: [5], ast: [6], fg3m: [7], pra: [4, 5, 6] };
    const LABEL = { pts: "PTS", reb: "REB", ast: "AST", fg3m: "3PM", pra: "PRA" };
    const statOf = (row, m) => COL[m].reduce((s, i) => s + row[i], 0);
    const clears = (v, line, side) => side === "u" ? v < line : v > line;
    const usToday = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
    const dayBefore = d => { const x = new Date(d + "T12:00:00Z"); x.setUTCDate(x.getUTCDate() - 1); return x.toISOString().slice(0, 10); };
    let saved = [];
    if (saveBtn || board || accBoard) {
      const { data } = await sb.from("saved_props").select("id, player_slug, market, line, side, game_date, created_at")
        .order("game_date", { ascending: false }).order("created_at", { ascending: false }).limit(100);
      saved = data || [];
    }
    const sameProp = (r, p) => r.player_slug === p.slug && r.market === p.m && Number(r.line) === Number(p.l) && r.side === p.s && r.game_date === p.gd;

    if (saveBtn) {
      const paintSave = () => {
        const p = window.slProp; if (!p) return;
        const on = saved.some(r => sameProp(r, p));
        saveBtn.classList.toggle("on", on);
        saveBtn.textContent = on ? "★ Saved" : "☆ Save line";
      };
      window.addEventListener("sl-prop", paintSave); paintSave();
      saveBtn.addEventListener("click", async () => {
        const p = window.slProp; if (!p || !p.gd) return;
        saveBtn.disabled = true;
        const hit = saved.find(r => sameProp(r, p));
        if (hit) {
          const { error } = await sb.from("saved_props").delete().eq("id", hit.id);
          if (!error) { saved = saved.filter(r => r !== hit); alertBox("Removed from your board"); }
        } else {
          const { data, error } = await sb.from("saved_props").insert({ player_slug: p.slug, market: p.m, line: p.l, side: p.s, game_date: p.gd }).select().single();
          if (!error && data) { saved.unshift(data); alertBox("Saved to your board"); }
          else if (error && /100/.test(error.message)) alertBox("You can save up to 100 lines.");
        }
        saveBtn.disabled = false; paintSave();
      });
      /* came back from signing up with a line to save */
      let pend = null; try { pend = JSON.parse(localStorage.getItem("sl-pending-save") || "null"); localStorage.removeItem("sl-pending-save"); } catch (e) {}
      if (pend && pend.slug && COL[pend.m] && pend.gd && !saved.some(r => sameProp(r, pend))) {
        const { data, error } = await sb.from("saved_props").insert({ player_slug: pend.slug, market: pend.m, line: pend.l, side: pend.s === "u" ? "u" : "o", game_date: pend.gd }).select().single();
        if (!error && data) { saved.unshift(data); alertBox("Saved to your board"); paintSave(); }
      }
    }

    function nbChance(p, m, line, side) {
      if (!p.est || !p.est[m] || !p.cal) return null;
      const [mu0, v] = p.est[m], mu = Math.max(mu0, 0.05), t = Math.floor(line) + 1;
      let pr, cdf = 0;
      if (v <= mu * 1.0001) { pr = Math.exp(-mu); for (let k = 0; k < t; k++) { cdf += pr; pr *= mu / (k + 1); } }
      else { const r = mu * mu / (v - mu), q = r / (r + mu); pr = Math.exp(r * Math.log(q)); for (let k = 0; k < t; k++) { cdf += pr; pr *= (k + r) / (k + 1) * (1 - q); } }
      let over = Math.min(Math.max(1 - cdf, 1e-6), 1 - 1e-6);
      const z = p.cal[0] * Math.log(over / (1 - over)) + p.cal[1];
      over = 100 / (1 + Math.exp(-z));
      const pc = side === "u" ? 100 - over : over;
      return pc < 0.5 ? "<1" : pc > 99.5 ? ">99" : String(Math.round(pc));
    }
    async function boardRows(rows) {
      const ps = await players([...new Set(rows.map(r => r.player_slug))]);
      const by = Object.fromEntries(ps.map(p => [p.s, p]));
      return rows.map(r => {
        const p = by[r.player_slug], line = Number(r.line);
        const out = { r, p, state: "pend", v: null };
        if (!p) return Object.assign(out, { state: "gone" });
        const g = p.log.find(x => x[0] === r.game_date);
        if (g) { out.v = statOf(g, r.market); out.state = clears(out.v, line, r.side) ? "hit" : "miss"; }
        else if (r.game_date < dayBefore(usToday)) out.state = "dnp";
        else if (r.game_date < usToday) out.state = "wait";
        if (out.state === "pend") {
          const last = p.log.slice(0, 10).map(x => statOf(x, r.market));
          out.l10 = [last.filter(v => clears(v, line, r.side)).length, last.length];
          out.est = p.nx && p.nx.slug.slice(0, 10) === r.game_date ? nbChance(p, r.market, line, r.side) : null;
        }
        return out;
      });
    }
    const dshort = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
    function rowHtml(x, removable) {
      const { r, p } = x, line = Number(r.line), side = r.side === "u" ? "Under" : "Over";
      const name = p ? esc(p.n) : esc(r.player_slug);
      const href = p ? `${root}players/${esc(p.s)}/?m=${r.market}&l=${line}${r.side === "u" ? "&s=u" : ""}` : "#";
      const opp = p && p.nx && p.nx.slug.slice(0, 10) === r.game_date ? ` · ${p.nx.home ? "vs" : "@"} ${esc(p.nx.opp)}` : "";
      let right;
      if (x.state === "hit") right = `<span class="bd-res hit">✓ ${x.v}</span>`;
      else if (x.state === "miss") right = `<span class="bd-res miss">✗ ${x.v}</span>`;
      else if (x.state === "dnp") right = `<span class="bd-res muted">Didn't play</span>`;
      else if (x.state === "wait") right = `<span class="bd-res muted">Result soon</span>`;
      else if (x.state === "gone") right = `<span class="bd-res muted">–</span>`;
      else right = `<span class="bd-now"><small>L10</small> <b>${x.l10[0]}/${x.l10[1]}</b>${x.est != null ? ` <small>est.</small> <b>${x.est}%</b>` : ""}</span>`;
      return `<div class="bd-row ${x.state}"><a href="${href}"><b>${name}</b><span>${side} ${line} ${LABEL[r.market]}${opp} · ${dshort(r.game_date)}</span></a>${right}${removable ? `<button type="button" class="bd-x" data-id="${r.id}" aria-label="Remove">×</button>` : ""}</div>`;
    }
    function record(list) {
      const h = list.filter(x => x.state === "hit").length, m = list.filter(x => x.state === "miss").length;
      return h + m ? `<span class="bd-rec">Record <b>${h}–${m}</b></span>` : "";
    }
    const EMPTY = `<div class="myp-empty"><b>Your board</b><span>Tap <b>☆ Save line</b> under any player's hit rates. Saved lines show here with tonight's numbers, and we mark them ✓ or ✗ after the game.</span></div>`;
    if (board) {
      const list = await boardRows(saved);
      const now = list.filter(x => x.state === "pend" || x.state === "wait");
      const done = list.filter(x => x.state === "hit" || x.state === "miss").slice(0, 6);
      board.innerHTML = list.length
        ? `<div class="sec-h"><h2>Your board</h2>${record(list)}<a class="link" href="${root}account/#board">All saved lines</a></div>
           <div class="bd">${now.length ? `<div class="bd-h">Tonight</div>${now.map(x => rowHtml(x)).join("")}` : ""}${done.length ? `<div class="bd-h">Latest results</div>${done.map(x => rowHtml(x)).join("")}` : ""}</div>`
        : EMPTY;
      board.hidden = false;
    }
    if (accBoard) {
      let list = await boardRows(saved);
      const paintAcc = () => {
        accBoard.innerHTML = `<div class="acc-fh" id="board">Your board <span class="muted">(${list.length})</span> ${record(list)}</div>` +
          (list.length ? `<div class="bd">${list.map(x => rowHtml(x, true)).join("")}</div>` : `<p class="muted small">No saved lines yet. Use <b>☆ Save line</b> on a player's page.</p>`);
      };
      paintAcc(); accBoard.hidden = false;
      accBoard.addEventListener("click", async e => {
        const b = e.target.closest("button.bd-x"); if (!b) return;
        b.disabled = true;
        const { error } = await sb.from("saved_props").delete().eq("id", b.dataset.id);
        if (!error) { list = list.filter(x => String(x.r.id) !== b.dataset.id); paintAcc(); } else b.disabled = false;
      });
    }

    /* ---- homepage: Your players ---- */
    if (myp) {
      const list = [...followed];
      if (!list.length) {
        myp.innerHTML = `<div class="myp-empty"><b>Your players</b><span>Tap <b>☆ Follow</b> on any player's page and they'll show up here.</span></div>`;
        myp.hidden = false;
      } else {
        const ps = await players(list.slice(0, 12));
        myp.innerHTML = `<div class="sec-h"><h2>Your players</h2><a class="link" href="${root}account/">Manage</a></div>
          <div class="myp-grid">${ps.map(p => {
            const num = p.num ? esc(p.num) : esc(p.n.split(" ").map(w => w[0]).join("").slice(0, 2));
            const nx = p.nx ? `<a class="myp-nx" href="${root}games/${esc(p.nx.slug)}/">${p.nx.home ? "vs" : "@"} ${esc(p.nx.opp)} · ${when(p.nx.time)}</a>` : `<span class="myp-nx muted">No game scheduled</span>`;
            const last5 = p.log.slice(0, 5).reverse().map(r => `<i>${r[4]}</i>`).join("");
            return `<div class="myp-card">
              <a class="myp-top" href="${root}players/${esc(p.s)}/"><span class="av av-sm jn" style="--tc:${p.c}">${num}</span><b>${esc(p.n)}</b>${p.inj ? `<span class="inj ${/^out/i.test(p.inj) ? "out" : "q"}">${esc(p.inj.toUpperCase())}</span>` : ""}</a>
              ${nx}
              <div class="myp-avg"><span><b>${avg(p, 4, 10)}</b>PTS</span><span><b>${avg(p, 5, 10)}</b>REB</span><span><b>${avg(p, 6, 10)}</b>AST</span><span class="muted small">last 10</span></div>
              <div class="myp-l5"><span class="muted small">Last 5 pts</span><span class="boxes">${last5}</span></div>
            </div>`;
          }).join("")}</div>`;
        myp.hidden = false;
      }
    }

    /* ---- account page: players you follow ---- */
    if (accFollows) {
      const list = [...followed];
      const ps = list.length ? await players(list) : [];
      const paint = () => {
        accFollows.innerHTML = `<div class="acc-fh">Players you follow <span class="muted">(${ps.length})</span></div>` + (ps.length
          ? ps.map(p => `<div class="acc-f"><a href="${root}players/${esc(p.s)}/">${esc(p.n)} <span class="muted">${esc(p.t)}</span></a><button type="button" data-s="${esc(p.s)}" aria-label="Unfollow ${esc(p.n)}">Unfollow</button></div>`).join("")
          : `<p class="muted small">None yet. Use <b>☆ Follow</b> on a player's page.</p>`);
      };
      paint();
      accFollows.hidden = false;
      accFollows.addEventListener("click", async e => {
        const b = e.target.closest("button[data-s]"); if (!b) return;
        b.disabled = true;
        const { error } = await sb.from("follows").delete().eq("player_slug", b.dataset.s);
        if (!error) { const i = ps.findIndex(p => p.s === b.dataset.s); if (i >= 0) ps.splice(i, 1); paint(); }
        else b.disabled = false;
      });
    }
  }
})();
