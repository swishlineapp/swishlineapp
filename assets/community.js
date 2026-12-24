/* swishline community: public members' saved lines (/community/) and public profiles (/u/<handle>).
   Only members who turned on "public profile" appear. The database never sends ids or emails. */
(function () {
  const cfg = (document.body.dataset.sb || "").split("|");
  const cm = document.getElementById("cm"), up = document.getElementById("up");
  const box = cm || up;
  if (!box) return;
  if (cfg.length !== 2 || !cfg[0]) { box.innerHTML = '<p class="muted">The community isn\'t available right now.</p>'; return; }
  const ROOT = "/";
  const teams = JSON.parse(box.dataset.teams || "{}");
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const LABEL = { pts: "PTS", reb: "REB", ast: "AST", fg3m: "3PM", pra: "PRA", stl: "STL", blk: "BLK", sb: "STL+BLK", pr: "PTS+REB", pa: "PTS+AST", ra: "REB+AST", tov: "TOV" };
  // columns in data/p/<slug>.json log rows: 0 date, 3 min, 4 pts, 5 reb, 6 ast, 7 3pm, 8 stl, 9 blk, 10 tov
  const COL = { pts: [4], reb: [5], ast: [6], fg3m: [7], pra: [4, 5, 6], stl: [8], blk: [9], sb: [8, 9], pr: [4, 5], pa: [4, 6], ra: [5, 6], tov: [10] };
  const today = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const dshort = d => new Date(d + "T12:00:00Z").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
  const lineText = r => `${r.s === "u" ? "Under" : "Over"} ${Number(r.l)} ${LABEL[r.m] || r.m}`;

  async function rpc(name, args) {
    const r = await fetch(cfg[0] + "/rest/v1/rpc/" + name, {
      method: "POST", headers: { apikey: cfg[1], Authorization: "Bearer " + cfg[1], "Content-Type": "application/json" }, body: JSON.stringify(args) });
    if (!r.ok) throw new Error("rpc " + r.status);
    return r.json();
  }
  let names = {};
  async function loadNames() {
    try { const d = await (await fetch(ROOT + "data/players.json")).json(); d.players.forEach(p => { names[p.slug] = p; }); } catch (e) {}
  }
  const logs = {};
  async function playerLog(slug) {
    if (!(slug in logs)) logs[slug] = fetch(ROOT + "data/p/" + encodeURIComponent(slug) + ".json").then(r => r.ok ? r.json() : null).catch(() => null);
    return logs[slug];
  }
  /* result of a saved line: hit / miss / void (didn't play) / wait (not played yet) */
  async function grade(r) {
    if (r.d >= today) return { st: "wait" };
    const p = await playerLog(r.p);
    if (!p || !COL[r.m]) return { st: "wait" };
    const g = p.log.find(x => x[0] === r.d);
    if (!g || !(g[3] > 0)) return { st: "void" };
    const v = COL[r.m].reduce((s, i) => s + (g[i] || 0), 0), l = Number(r.l);
    return { st: (r.s === "u" ? v < l : v > l) ? "hit" : "miss", v };
  }
  const avatar = (m, size) => {
    const col = (m.tm || m.at) && teams[m.tm || m.at] || "#6D3BFF";
    const txt = m.an || (m.dn || m.h || "?").trim().slice(0, 1).toUpperCase();
    return m.au
      ? `<span class="av av-${size} jn pic" style="--tc:${col};background-image:url('${esc(m.au).replace(/'/g, "")}')"></span>`
      : `<span class="av av-${size} jn" style="--tc:${col}">${esc(txt)}</span>`;
  };
  const badge = m => m.fm ? '<span class="fm-badge sm">★ Founding</span>' : "";
  const who = m => `<a class="cm-who" href="${ROOT}u/${encodeURIComponent(m.h)}">${avatar(m, "sm")}<span><b>${esc(m.dn || "@" + m.h)}</b>${m.dn ? `<small>@${esc(m.h)}</small>` : ""}</span>${badge(m)}</a>`;
  const playerLink = r => `${ROOT}players/${encodeURIComponent(r.p)}/?m=${r.m}&l=${Number(r.l)}${r.s === "u" ? "&s=u" : ""}`;
  const pname = slug => (names[slug] && names[slug].name) || slug.replace(/-/g, " ").replace(/\b\w/g, c => c.toUpperCase());

  function resultPill(g) {
    if (g.st === "hit") return `<span class="cm-res hit">✓ ${g.v}</span>`;
    if (g.st === "miss") return `<span class="cm-res miss">✗ ${g.v}</span>`;
    if (g.st === "void") return `<span class="cm-res void">Didn't play</span>`;
    return "";
  }
  function addBtn(r) {
    if (r.d < today) return "";
    return `<button type="button" class="pbtn cm-add" data-p="${esc(r.p)}" data-m="${esc(r.m)}" data-l="${Number(r.l)}" data-s="${r.s === "u" ? "u" : "o"}" data-d="${esc(r.d)}">+ Add to my board</button>`;
  }
  async function lineRow(r, withWho, n) {
    const g = await grade(r);
    const cnt = n ? `<span class="cm-n">${n} members</span>` : "";
    return `<div class="cm-row ${g.st}">${withWho ? who(r) : ""}<a class="cm-line" href="${playerLink(r)}"><b>${esc(pname(r.p))}</b><span>${esc(lineText(r))} · ${esc(dshort(r.d))}</span></a>${cnt}${resultPill(g)}${addBtn(r)}</div>`;
  }

  /* ---- add a line to my board (signed in: save now; signed out: remember it and go to sign-in) ---- */
  const signedIn = () => { try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (/^sb-.*-auth-token$/.test(k) && localStorage.getItem(k)) return true; } } catch (e) {} return false; };
  function loadLib() {
    if (window.supabase) return Promise.resolve();
    return new Promise((ok, bad) => { const s = document.createElement("script"); s.src = ROOT + "assets/vendor/supabase.js"; s.onload = ok; s.onerror = bad; document.head.appendChild(s); });
  }
  let sbc = null;
  box.addEventListener("click", async e => {
    const b = e.target.closest(".cm-add"); if (!b) return;
    const p = { slug: b.dataset.p, m: b.dataset.m, l: Number(b.dataset.l), s: b.dataset.s, gd: b.dataset.d };
    if (!signedIn()) {
      try { localStorage.setItem("sl-pending-save", JSON.stringify(p)); localStorage.setItem("sl-after-login", location.pathname); } catch (err) {}
      location.href = ROOT + "account/?save=1";
      return;
    }
    b.disabled = true; b.textContent = "Adding…";
    try {
      await loadLib();
      sbc = sbc || window.supabase.createClient(cfg[0], cfg[1], { auth: { persistSession: true, flowType: "pkce" } });
      const { error } = await sbc.from("saved_props").insert({ player_slug: p.slug, market: p.m, line: p.l, side: p.s, game_date: p.gd });
      if (error && !/duplicate|unique|23505/i.test((error.message || "") + (error.code || ""))) throw error;
      b.textContent = error ? "Already on your board ✓" : "Added to your board ✓";
      b.classList.add("done");
    } catch (err) { b.disabled = false; b.textContent = "Couldn't add, try again"; }
  });

  /* ---- /community/ ---- */
  async function community() {
    const from = new Date(Date.now() - 7 * 864e5).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
    let rows = [];
    try { [rows] = await Promise.all([rpc("community_lines", { p_from: from }), loadNames()]); }
    catch (e) { cm.innerHTML = '<p class="muted">Couldn\'t load the community right now. Please refresh in a moment.</p>'; return; }
    if (!rows.length) {
      cm.innerHTML = `<div class="cm-empty"><b>No public members yet.</b><span>Be the first: turn on your public profile and your saved lines show up here for everyone.</span><a class="pbtn pri" href="${ROOT}account/">Go to my account</a></div>`;
      return;
    }
    const next = rows.filter(r => r.d >= today), past = rows.filter(r => r.d < today);
    // popular: the lines most members saved for upcoming games
    const key = r => [r.p, r.m, r.l, r.s, r.d].join("|");
    const counts = {};
    next.forEach(r => { counts[key(r)] = (counts[key(r)] || { r, n: 0 }); counts[key(r)].n++; });
    const popular = Object.values(counts).filter(x => x.n >= 2).sort((a, b) => b.n - a.n).slice(0, 5);
    let html = "";
    if (popular.length) {
      html += `<section class="cm-sec"><div class="sec-h"><h2>Most saved for the next games</h2></div><div class="cm-list">` +
        (await Promise.all(popular.map(x => lineRow(x.r, false, x.n)))).join("") + `</div></section>`;
    }
    html += `<section class="cm-sec"><div class="sec-h"><h2>Lines for the next games</h2></div>` +
      (next.length ? `<div class="cm-list">${(await Promise.all(next.slice(0, 60).map(r => lineRow(r, true)))).join("")}</div>` : '<p class="muted">No lines saved for the next games yet.</p>') + `</section>`;
    if (past.length) html += `<section class="cm-sec"><div class="sec-h"><h2>Recent results</h2></div><div class="cm-list">${(await Promise.all(past.slice(0, 60).map(r => lineRow(r, true)))).join("")}</div></section>`;
    // records over these 7 days
    const rec = {};
    for (const r of past) {
      const g = await grade(r);
      if (g.st !== "hit" && g.st !== "miss") continue;
      rec[r.h] = rec[r.h] || { m: r, w: 0, l: 0 };
      rec[r.h][g.st === "hit" ? "w" : "l"]++;
    }
    const board = Object.values(rec).filter(x => x.w + x.l >= 3).sort((a, b) => (b.w / (b.w + b.l)) - (a.w / (a.w + a.l)) || b.w - a.w).slice(0, 10);
    if (board.length) html = `<section class="cm-sec"><div class="sec-h"><h2>Best records this week</h2></div><div class="cm-list">${board.map((x, i) =>
      `<div class="cm-row"><span class="tc-k">${i + 1}</span>${who(x.m)}<span class="cm-rec"><b>${x.w}–${x.l}</b><small>${Math.round(100 * x.w / (x.w + x.l))}%</small></span></div>`).join("")}</div><p class="muted small">Members with 3 or more results in the last 7 days.</p></section>` + html;
    cm.innerHTML = html;
  }

  /* ---- /u/<handle> ---- */
  async function profile() {
    const h = (decodeURIComponent(location.pathname.split("/u/")[1] || "").split("/")[0] || new URLSearchParams(location.search).get("h") || "").toLowerCase();
    if (!/^[a-z0-9_]{3,20}$/.test(h)) { up.innerHTML = notFound(); return; }
    let m = null, me = null;
    try { [m, me] = await Promise.all([rpc("public_profile", { p_handle: h }), myProfile(), loadNames()]); } catch (e) {}
    const mine = !!(me && me.handle === h);
    if (mine && m && m.priv) m = Object.assign(await ownData(me), { priv: true });   // owners always see their own lines
    if (!m) { up.innerHTML = notFound(); return; }
    document.title = `${m.dn || "@" + m.h} (@${m.h}) · swishline`;
    const lines = m.lines || [];
    const graded = await Promise.all(lines.map(async r => ({ r, g: await grade(r) })));
    const w = graded.filter(x => x.g.st === "hit").length, l = graded.filter(x => x.g.st === "miss").length;
    const next = graded.filter(x => x.g.st === "wait" && x.r.d >= today), past = graded.filter(x => x.r.d < today).slice(0, 40);
    const favs = (m.follows || []).map(s => `<a class="cm-chip" href="${ROOT}players/${encodeURIComponent(s)}/">${esc(pname(s))}</a>`).join("");
    const rowHtml = async x => (await lineRow(Object.assign({}, x.r), false));
    const ownBar = !mine ? "" : (me.is_public
      ? `<div class="up-own"><span>This is your public profile. Anyone with the link can see it.</span><a class="pbtn" href="${ROOT}account/">Edit profile &amp; settings</a></div>`
      : `<div class="up-own priv"><span><b>Your lines are hidden.</b> Visitors see your name and picture, but not your saved lines, record or players. Only you see them below.</span><button class="pbtn pri" type="button" id="up-go">Show my lines</button><a class="pbtn" href="${ROOT}account/">Edit profile &amp; settings</a></div>`);
    up.innerHTML = ownBar + `
<section class="up-head">${avatar(m, "lg")}<div class="up-id"><h1>${esc(m.dn || "@" + m.h)}</h1><span class="muted">${m.dn ? "@" + esc(m.h) + " · " : ""}member since ${esc(new Date(m.since + "T12:00:00Z").toLocaleDateString(undefined, { month: "long", year: "numeric", timeZone: "UTC" }))}</span>${badge(m)}</div>
  ${m.priv && !mine ? "" : `<div class="up-rec"><b>${w}–${l}</b><span>${w + l ? Math.round(100 * w / (w + l)) + "% of saved lines came true" : "No results yet"}</span></div>`}</section>
${m.priv && !mine ? `<p class="muted up-priv">This member keeps their saved lines and record private.</p>` : ""}
${favs ? `<section class="cm-sec"><div class="sec-h"><h2>Favourite players</h2></div><div class="cm-chips">${favs}</div></section>` : ""}
${m.priv && !mine ? "" : `<section class="cm-sec"><div class="sec-h"><h2>Lines for the next games</h2></div>${next.length ? `<div class="cm-list">${(await Promise.all(next.map(rowHtml))).join("")}</div>` : '<p class="muted">Nothing saved for the next games.</p>'}</section>
${past.length ? `<section class="cm-sec"><div class="sec-h"><h2>Results</h2></div><div class="cm-list">${(await Promise.all(past.map(rowHtml))).join("")}</div></section>` : ""}`}
<p class="muted small tc-foot"><a href="${ROOT}community/">← Back to the community</a></p>`;
  }
  /* the signed-in member's own profile row (null when signed out) */
  async function myProfile() {
    if (!signedIn()) return null;
    try {
      await loadLib();
      sbc = sbc || window.supabase.createClient(cfg[0], cfg[1], { auth: { persistSession: true, flowType: "pkce" } });
      const { data: ses } = await sbc.auth.getSession();
      const u = ses && ses.session && ses.session.user; if (!u) return null;
      const { data } = await sbc.from("profiles").select("handle, display_name, avatar_url, avatar_num, avatar_team, member_no, created_at, is_public").eq("id", u.id).maybeSingle();
      if (data) { data.uid = u.id; try { localStorage.setItem("sl-handle", data.handle || ""); } catch (e) {} }
      return data;
    } catch (e) { return null; }
  }
  async function ownData(me) {
    const [{ data: lines }, { data: fol }] = await Promise.all([
      sbc.from("saved_props").select("player_slug, market, line, side, game_date").order("game_date", { ascending: false }).limit(200),
      sbc.from("follows").select("player_slug")]);
    return { h: me.handle, dn: me.display_name, au: me.avatar_url, an: me.avatar_num, at: me.avatar_team, fm: me.member_no <= 100,
             since: String(me.created_at).slice(0, 10), follows: (fol || []).map(f => f.player_slug),
             lines: (lines || []).map(r => ({ p: r.player_slug, m: r.market, l: r.line, s: r.side, d: r.game_date })) };
  }
  box.addEventListener("click", async e => {
    if (!e.target.closest("#up-go")) return;
    const b = e.target.closest("#up-go"); b.disabled = true; b.textContent = "Saving…";
    const me = await myProfile();
    const { error } = me ? await sbc.from("profiles").update({ is_public: true, public_at: new Date().toISOString() }).eq("id", me.uid) : { error: true };
    if (error) { b.disabled = false; b.textContent = "Couldn't do that, try again"; return; }
    location.reload();
  });
  const notFound = () => `<div class="cm-empty"><b>No member with that username.</b><span>Check the spelling, or browse the community.</span><a class="pbtn" href="${ROOT}community/">See the community</a></div>`;

  (cm ? community() : profile());
})();
