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
  if (!followBtn && !myp && !accFollows) return;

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
