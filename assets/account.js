/* swishline accounts: email-link and Google sign-in through Supabase. */
(function () {
  const $ = id => document.getElementById(id);
  const cfg = JSON.parse($("sbcfg").textContent);
  if (!window.supabase || !cfg.url) return;
  const sb = window.supabase.createClient(cfg.url, cfg.key, { auth: { flowType: "pkce", detectSessionInUrl: true, persistSession: true } });
  const here = location.origin + location.pathname;
  const PENDING = "sl-pending-prefs";
  const store = {
    get() { try { return JSON.parse(localStorage.getItem(PENDING) || "null"); } catch (e) { return null; } },
    set(v) { try { localStorage.setItem(PENDING, JSON.stringify(v)); } catch (e) {} },
    clear() { try { localStorage.removeItem(PENDING); } catch (e) {} },
  };
  const say = (el, text, bad) => { el.textContent = text; el.classList.toggle("bad", !!bad); };
  /* usernames: same rules as the database (3-20 of a-z 0-9 _), no reserved or rude words */
  const DEFAULT_HANDLE = /^user\d+$/;
  const RUDE = /(fuck|shit|bitch|cunt|nigg|fag|whore|slut|dick|pussy|rape|nazi|hitler|porn|sex|kill)/i;
  function handleProblem(h) {
    if (!/^[a-z0-9_]{3,20}$/.test(h)) return "Username: 3 to 20 lowercase letters, numbers or _.";
    if (/(swishline|admin|support|official|moderator|staff|nba)/.test(h) || DEFAULT_HANDLE.test(h)) return "That username is reserved, please pick another.";
    if (RUDE.test(h)) return "Please keep your username friendly.";
    return "";
  }
  const cleanHandle = el => { el.value = el.value.toLowerCase().replace(/[^a-z0-9_]/g, ""); };

  /* ---- founding members: the first 100 accounts keep a badge for good ---- */
  const FOUNDING = 100;
  sb.rpc("founding_spots_left").then(({ data, error }) => {
    if (error || typeof data !== "number" || data <= 0 || !$("acc-in").hidden) return;
    const p = document.createElement("p");
    p.className = "acc-spots";
    p.innerHTML = `<span class="fm-badge">★ Founding member</span> The first ${FOUNDING} members keep this badge for good. <b>${data} of ${FOUNDING} spots left.</b>`;
    $("acc-intro").after(p);
  });

  /* ---- profile: display name, @handle, jersey-style avatar ---- */
  const BLOCK = /(fuck|shit|bitch|cunt|nigg|fag|whore|slut|dick|pussy|rape|nazi|hitler|porn|sex|kill)/i;
  function profile(user, prof) {
    const box = $("prof"); if (!box) return;
    const teams = JSON.parse(box.dataset.teams || "{}");
    const sel = $("prof-team");
    sel.innerHTML = `<option value="">swishline violet</option>` + Object.keys(teams).map(t => `<option value="${t}">${t}</option>`).join("");
    const setPic = (av, url) => {
      av.classList.toggle("pic", !!url);
      av.style.backgroundImage = url ? `url("${url.replace(/"/g, "")}")` : "";
      if (url) av.textContent = "";
    };
    const paint = () => {
      const av = $("prof-av"), num = prof.avatar_num, col = (prof.avatar_team && teams[prof.avatar_team]) || "#6D3BFF";
      av.style.setProperty("--tc", col);
      av.textContent = num || (prof.display_name || "?").trim().slice(0, 1).toUpperCase() || "?";
      setPic(av, prof.avatar_url);
      $("prof-rm").hidden = !prof.avatar_url;
      $("prof-name").textContent = prof.display_name || "Member #" + prof.member_no;
      $("prof-handle").textContent = prof.handle ? "@" + prof.handle : "Add a handle so friends can find you";
      $("prof-badge").innerHTML = prof.member_no <= FOUNDING ? '<span class="fm-badge">★ Founding member</span>' : "";
    };
    paint();
    // public profile switch
    const pub = $("prof-public"), link = $("prof-link");
    const paintPub = () => { pub.checked = !!prof.is_public; link.hidden = !prof.handle; if (prof.handle) link.href = "/u/" + encodeURIComponent(prof.handle); };
    paintPub();
    pub.onchange = async () => {
      const on = pub.checked, m = $("prof-msg");
      const { error } = await sb.from("profiles").update({ is_public: on, public_at: on ? new Date().toISOString() : null }).eq("id", user.id);
      if (error) { pub.checked = !on; return say(m, "Couldn't save that, please try again.", true); }
      prof.is_public = on; paintPub();
      say(m, on ? "Your lines now show on your profile and the Community page." : "Your lines are hidden. Your profile page shows only your name and picture.");
    };
    const open = on => { $("prof-form").hidden = !on; $("prof-edit").hidden = on; if (on) {
      $("prof-dn").value = prof.display_name || ""; $("prof-h").value = prof.handle || "";
      $("prof-num").value = prof.avatar_num || ""; sel.value = prof.avatar_team || ""; $("prof-dn").focus(); } };
    $("prof-edit").onclick = () => open(true);
    $("prof-cancel").onclick = () => { open(false); say($("prof-msg"), ""); };
    // live preview while editing
    const preview = () => { const av = $("prof-av"); av.style.setProperty("--tc", teams[sel.value] || "#6D3BFF");
      if (!prof.avatar_url) av.textContent = $("prof-num").value.replace(/\D/g, "") || ($("prof-dn").value.trim().slice(0, 1).toUpperCase() || "?"); };
    // photo: cropped to a square, shrunk to 256 px and saved as WebP (or JPEG) before upload
    // photo: pick a file, then move and zoom it in a round preview, then save a 256 px square
    const crop = { img: null, z: 1, x: 0, y: 0, base: 1 };
    const cv = $("prof-cv"), cx = cv.getContext("2d"), C = cv.width;
    const clamp = () => {
      const w = crop.img.naturalWidth * crop.base * crop.z, h = crop.img.naturalHeight * crop.base * crop.z;
      crop.x = Math.min(0, Math.max(C - w, crop.x)); crop.y = Math.min(0, Math.max(C - h, crop.y));
    };
    const draw = () => {
      if (!crop.img) return;
      clamp();
      const s = crop.base * crop.z;
      cx.clearRect(0, 0, C, C);
      cx.drawImage(crop.img, crop.x, crop.y, crop.img.naturalWidth * s, crop.img.naturalHeight * s);
    };
    const zoomTo = z => {  // zoom around the middle of the preview
      const s0 = crop.base * crop.z, s1 = crop.base * z, mid = C / 2;
      crop.x = mid - (mid - crop.x) * s1 / s0; crop.y = mid - (mid - crop.y) * s1 / s0; crop.z = z; draw();
    };
    $("prof-z").oninput = () => zoomTo(parseFloat($("prof-z").value) || 1);
    let drag = null;
    cv.addEventListener("pointerdown", e => { drag = { x: e.clientX, y: e.clientY }; cv.setPointerCapture(e.pointerId); });
    cv.addEventListener("pointermove", e => {
      if (!drag) return;
      const k = C / cv.getBoundingClientRect().width;     // screen pixels -> canvas pixels
      crop.x += (e.clientX - drag.x) * k; crop.y += (e.clientY - drag.y) * k; drag = { x: e.clientX, y: e.clientY }; draw();
    });
    ["pointerup", "pointercancel"].forEach(t => cv.addEventListener(t, () => { drag = null; }));
    cv.addEventListener("wheel", e => { e.preventDefault(); const z = Math.min(4, Math.max(1, crop.z * (e.deltaY < 0 ? 1.08 : 1 / 1.08))); $("prof-z").value = z; zoomTo(z); }, { passive: false });
    const closeCrop = () => { $("prof-crop").hidden = true; if (crop.img) URL.revokeObjectURL(crop.img.src); crop.img = null; };
    $("prof-crop-x").onclick = () => { closeCrop(); say($("prof-msg"), ""); };
    $("prof-up").onclick = () => $("prof-file").click();
    $("prof-file").onchange = async () => {
      const f = $("prof-file").files[0], m = $("prof-msg"); $("prof-file").value = "";
      if (!f) return;
      if (!/^image\/(jpeg|png|webp)$/.test(f.type)) return say(m, "Please pick a JPG, PNG or WebP picture.", true);
      if (f.size > 15 * 1024 * 1024) return say(m, "That picture is too big (15 MB max).", true);
      try {
        const img = await new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = URL.createObjectURL(f); });
        crop.img = img; crop.z = 1; $("prof-z").value = 1;
        crop.base = C / Math.min(img.naturalWidth, img.naturalHeight);           // fill the circle at zoom 1
        crop.x = (C - img.naturalWidth * crop.base) / 2; crop.y = (C - img.naturalHeight * crop.base) / 2;
        $("prof-crop").hidden = false; say(m, ""); draw();
        $("prof-crop").scrollIntoView({ behavior: "smooth", block: "center" });
      } catch (e) { say(m, "Couldn't open that picture, please try another one.", true); }
    };
    $("prof-crop-ok").onclick = async () => {
      const m = $("prof-msg"); if (!crop.img) return;
      $("prof-crop-ok").disabled = true; say(m, "Uploading…");
      try {
        const S = 256, out = document.createElement("canvas"); out.width = out.height = S;
        const k = S / C, s = crop.base * crop.z * k;
        out.getContext("2d").drawImage(crop.img, crop.x * k, crop.y * k, crop.img.naturalWidth * s, crop.img.naturalHeight * s);
        let blob = await new Promise(ok => out.toBlob(ok, "image/webp", 0.85)), type = "image/webp", ext = "webp";
        if (!blob || blob.type !== "image/webp") { blob = await new Promise(ok => out.toBlob(ok, "image/jpeg", 0.85)); type = "image/jpeg"; ext = "jpg"; }
        const path = `${user.id}/avatar.${ext}`;
        const up = await sb.storage.from("avatars").upload(path, blob, { upsert: true, contentType: type, cacheControl: "3600" });
        if (up.error) throw up.error;
        const url = sb.storage.from("avatars").getPublicUrl(path).data.publicUrl + "?v=" + Date.now();
        const { error } = await sb.from("profiles").update({ avatar_url: url }).eq("id", user.id);
        if (error) throw error;
        prof.avatar_url = url; closeCrop(); paint(); say(m, "Photo saved ✓");
      } catch (e) { say(m, "Couldn't upload that picture, please try another one.", true); }
      $("prof-crop-ok").disabled = false;
    };
    $("prof-rm").onclick = async () => {
      const m = $("prof-msg");
      const { error } = await sb.from("profiles").update({ avatar_url: null }).eq("id", user.id);
      if (error) return say(m, "Couldn't remove it, please try again.", true);
      await sb.storage.from("avatars").remove([`${user.id}/avatar.webp`, `${user.id}/avatar.jpg`]);
      prof.avatar_url = null; paint(); say(m, "Photo removed.");
    };
    ["prof-num", "prof-dn"].forEach(id => $(id).oninput = preview); sel.onchange = preview;
    $("prof-h").oninput = () => { $("prof-h").value = $("prof-h").value.toLowerCase().replace(/[^a-z0-9_]/g, ""); };
    $("prof-form").onsubmit = async e => {
      e.preventDefault();
      const m = $("prof-msg");
      const dn = $("prof-dn").value.trim().replace(/\s+/g, " "), h = $("prof-h").value.trim(), num = $("prof-num").value.trim(), team = sel.value;
      if (dn.length > 30) return say(m, "Display name: 30 characters at most.", true);
      if (handleProblem(h)) return say(m, handleProblem(h), true);
      if (BLOCK.test(dn) || BLOCK.test(h)) return say(m, "Please keep your name and handle friendly.", true);
      if (num && !/^\d{1,2}$/.test(num)) return say(m, "Jersey number: 0 to 99.", true);
      const upd = { display_name: dn || null, handle: h, avatar_num: num || null, avatar_team: team || null };
      $("prof-save").disabled = true; say(m, "Saving…");
      const { error } = await sb.from("profiles").update(upd).eq("id", user.id);
      $("prof-save").disabled = false;
      if (error) return say(m, /duplicate|unique|23505/i.test(error.message + error.code) ? "That handle is taken, try another." : "Couldn't save that, please try again.", true);
      Object.assign(prof, upd); paint(); open(false); say(m, "Profile saved ✓");
      try { localStorage.setItem("sl-handle", prof.handle || ""); } catch (e) {}
    };
  }

  /* ---- signed out ---- */
  const msg = $("acc-msg");
  $("acc-handle").addEventListener("input", () => cleanHandle($("acc-handle")));
  function needHandle() {
    const p = handleProblem($("acc-handle").value.trim());
    if (!p) return false;
    say(msg, p, true); $("acc-handle").focus(); return true;
  }
  function needAge() {
    if ($("acc-age").checked) return false;
    say(msg, "Please confirm you're of legal age first.", true);
    $("acc-age").focus();
    return true;
  }
  $("acc-form").addEventListener("submit", async e => {
    e.preventDefault();
    const email = $("acc-email").value.trim();
    if (needHandle()) return;
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { say(msg, "That email address doesn't look right.", true); return; }
    if (needAge()) return;
    const btn = $("acc-send"); btn.disabled = true; say(msg, "Sending…");
    const mkt = $("acc-mkt").checked;
    store.set({ age_ok: true, marketing_opt_in: mkt, hide: $("acc-hide").checked, handle: $("acc-handle").value.trim() });
    const { error } = await sb.auth.signInWithOtp({ email, options: { emailRedirectTo: here, data: { age_ok: true, marketing_opt_in: mkt } } });
    btn.disabled = false;
    if (error) { say(msg, /rate/i.test(error.message) ? "Too many tries, please wait a minute and try again." : "Couldn't send the email: " + error.message, true); return; }
    say(msg, "Check your inbox: we sent a sign-in link to " + email + ". It works once, in this browser.");
  });
  $("acc-google").addEventListener("click", async () => {
    if (needHandle() || needAge()) return;
    store.set({ age_ok: true, marketing_opt_in: $("acc-mkt").checked, hide: $("acc-hide").checked, handle: $("acc-handle").value.trim() });
    const { error } = await sb.auth.signInWithOAuth({ provider: "google", options: { redirectTo: here } });
    if (error) say(msg, "Google sign-in isn't available right now.", true);
  });

  /* ---- signed in ---- */
  const msg2 = $("acc-msg2");
  let shownFor = null;
  async function showMember(user) {
    if (shownFor === user.id) return;   // sign-in events can fire more than once
    shownFor = user.id;
    $("acc-out").hidden = true; $("acc-in").hidden = false;
    const hb = $("acct"); if (hb) { (hb.querySelector("span") || hb).textContent = "Profile"; hb.setAttribute("aria-label", "My profile"); hb.classList.add("in"); }
    $("acc-title").textContent = "You're in.";
    $("acc-intro").textContent = "Thanks for joining early. You'll keep your early-member status if swishline launches paid features.";
    $("acc-mail").textContent = user.email || "";
    let { data: prof } = await sb.from("profiles").select("member_no, created_at, age_confirmed, marketing_opt_in, display_name, handle, avatar_num, avatar_team, avatar_url, is_public").eq("id", user.id).maybeSingle();
    // Choices made before a Google sign-in (or a link opened elsewhere) are saved now.
    const pending = store.get();
    if (prof && pending) {
      const upd = {};
      if (pending.age_ok && !prof.age_confirmed) upd.age_confirmed = true;
      if (pending.marketing_opt_in && !prof.marketing_opt_in) { upd.marketing_opt_in = true; upd.marketing_opt_in_at = new Date().toISOString(); }
      if (pending.hide && prof.is_public) { upd.is_public = false; upd.public_at = null; }
      if (Object.keys(upd).length) { await sb.from("profiles").update(upd).eq("id", user.id); Object.assign(prof, upd); }
      // the username picked on the sign-up form (if it got taken meanwhile, they pick another below)
      if (pending.handle && DEFAULT_HANDLE.test(prof.handle || "") && !handleProblem(pending.handle)) {
        const { error } = await sb.from("profiles").update({ handle: pending.handle }).eq("id", user.id);
        if (!error) prof.handle = pending.handle;
      }
    }
    store.clear();
    if (!prof) { say(msg2, "Your account is being set up. Refresh in a moment.", true); return; }
    // No username yet (account made before usernames were asked, or the one they picked was taken): ask for one first.
    if (!prof.handle || DEFAULT_HANDLE.test(prof.handle)) {
      const pick = $("acc-pick"), inp = $("pick-h"), pm = $("pick-msg");
      pick.hidden = false; $("prof").hidden = true;
      if (pending && pending.handle) say(pm, "@" + pending.handle + " was just taken, please pick another.", true);
      inp.oninput = () => cleanHandle(inp);
      inp.focus();
      await new Promise(done => {
        pick.onsubmit = async e => {
          e.preventDefault();
          const h = inp.value.trim(), p = handleProblem(h);
          if (p) return say(pm, p, true);
          $("pick-save").disabled = true; say(pm, "Saving…");
          const { error } = await sb.from("profiles").update({ handle: h }).eq("id", user.id);
          $("pick-save").disabled = false;
          if (error) return say(pm, /duplicate|unique|23505/i.test(error.message + error.code) ? "@" + h + " is taken, try another." : "Couldn't save that, please try again.", true);
          prof.handle = h; pick.hidden = true; $("prof").hidden = false; done();
        };
      });
    }
    // Came here from a player's Follow button? Go back there now that they're signed in.
    let back = null; try { back = localStorage.getItem("sl-after-login"); localStorage.removeItem("sl-after-login"); } catch (e) {}
    if (back && /^\/[a-z0-9\-\/]*$/.test(back)) { try { localStorage.setItem("sl-handle", prof.handle); } catch (e) {} location.replace(back); return; }
    window.dispatchEvent(new Event("sl-member"));
    $("acc-no").textContent = "#" + prof.member_no;
    document.querySelectorAll(".acc-spots").forEach(x => x.remove());
    if (prof.member_no <= FOUNDING && !document.querySelector(".acc-fm")) {
      const b = document.createElement("div");
      b.className = "acc-fm";
      b.innerHTML = `<span>★ You're one of the first ${FOUNDING} people to join swishline. Your founding member badge stays on your account for good.</span>`;
      $("acc-no").closest(".acc-card").prepend(b);
      $("acc-intro").textContent = "Thanks for joining early. You're a founding member, and you'll keep your early-member status if swishline launches paid features.";
    }
    try { localStorage.setItem("sl-handle", prof.handle || ""); } catch (e) {}
    if (hb && prof.handle) hb.href = "/u/" + encodeURIComponent(prof.handle);
    profile(user, prof);
    $("acc-since").textContent = new Date(prof.created_at).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
    $("acc-mkt2").checked = !!prof.marketing_opt_in;
    $("acc-age-ask").hidden = !!prof.age_confirmed;
    $("acc-mkt2").onchange = async () => {
      const on = $("acc-mkt2").checked;
      const { error } = await sb.from("profiles").update({ marketing_opt_in: on, marketing_opt_in_at: on ? new Date().toISOString() : null }).eq("id", user.id);
      say(msg2, error ? "Couldn't save that, please try again." : (on ? "Done: we'll email you when paid features launch." : "Done: no emails from us."), !!error);
    };
    $("acc-age2").onchange = async () => {
      if (!$("acc-age2").checked) return;
      const { error } = await sb.from("profiles").update({ age_confirmed: true }).eq("id", user.id);
      if (!error) $("acc-age-ask").hidden = true;
    };
  }
  $("acc-out-btn").addEventListener("click", async () => { try { localStorage.removeItem("sl-handle"); } catch (e) {} await sb.auth.signOut(); location.replace(here); });
  let armed = false;
  $("acc-del").addEventListener("click", async () => {
    const b = $("acc-del");
    if (!armed) { armed = true; b.textContent = "Click again to delete everything"; setTimeout(() => { armed = false; b.textContent = "Delete my account"; }, 6000); return; }
    b.disabled = true;
    const { error } = await sb.rpc("delete_my_account");
    if (error) { b.disabled = false; say(msg2, "Couldn't delete the account. Email swishlineapp@gmail.com and we'll do it.", true); return; }
    try { localStorage.removeItem("sl-handle"); } catch (e) {}
    await sb.auth.signOut();
    say(msg2, "Your account and its data have been deleted.");
    setTimeout(() => location.replace(here), 1500);
  });

  async function render() {
    const { data } = await sb.auth.getSession();
    const user = data.session && data.session.user;
    if (user) await showMember(user);
    else { $("acc-in").hidden = true; $("acc-out").hidden = false; }
    const q = new URLSearchParams(location.search);
    if (q.get("follow") && !user) say(msg, "Join free to follow players. It takes 30 seconds.");
    if (q.get("save") && !user) say(msg, "Join free to save this line. We'll track it on your board and mark it ✓ or ✗ after the game.");
    if (q.get("error_description")) say(msg, "Sign-in didn't work: " + q.get("error_description") + ". Please try again.", true);
    if (q.has("code") || q.has("error_description")) history.replaceState(null, "", here);
  }
  sb.auth.onAuthStateChange((ev) => { if (ev === "SIGNED_IN") render(); });
  render();
})();
