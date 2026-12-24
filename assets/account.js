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

  /* ---- founding members: the first 100 accounts keep a badge for good ---- */
  const FOUNDING = 100;
  sb.rpc("founding_spots_left").then(({ data, error }) => {
    if (error || typeof data !== "number" || data <= 0 || !$("acc-in").hidden) return;
    const p = document.createElement("p");
    p.className = "acc-spots";
    p.innerHTML = `<span class="fm-badge">★ Founding member</span> The first ${FOUNDING} members keep this badge for good. <b>${data} of ${FOUNDING} spots left.</b>`;
    $("acc-intro").after(p);
  });

  /* ---- signed out ---- */
  const msg = $("acc-msg");
  function needAge() {
    if ($("acc-age").checked) return false;
    say(msg, "Please confirm you're of legal age first.", true);
    $("acc-age").focus();
    return true;
  }
  $("acc-form").addEventListener("submit", async e => {
    e.preventDefault();
    const email = $("acc-email").value.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { say(msg, "That email address doesn't look right.", true); return; }
    if (needAge()) return;
    const btn = $("acc-send"); btn.disabled = true; say(msg, "Sending…");
    const mkt = $("acc-mkt").checked;
    store.set({ age_ok: true, marketing_opt_in: mkt });
    const { error } = await sb.auth.signInWithOtp({ email, options: { emailRedirectTo: here, data: { age_ok: true, marketing_opt_in: mkt } } });
    btn.disabled = false;
    if (error) { say(msg, /rate/i.test(error.message) ? "Too many tries, please wait a minute and try again." : "Couldn't send the email: " + error.message, true); return; }
    say(msg, "Check your inbox: we sent a sign-in link to " + email + ". It works once, in this browser.");
  });
  $("acc-google").addEventListener("click", async () => {
    if (needAge()) return;
    store.set({ age_ok: true, marketing_opt_in: $("acc-mkt").checked });
    const { error } = await sb.auth.signInWithOAuth({ provider: "google", options: { redirectTo: here } });
    if (error) say(msg, "Google sign-in isn't available right now.", true);
  });

  /* ---- signed in ---- */
  const msg2 = $("acc-msg2");
  async function showMember(user) {
    $("acc-out").hidden = true; $("acc-in").hidden = false;
    const hb = $("acct"); if (hb) { (hb.querySelector("span") || hb).textContent = "Account"; hb.setAttribute("aria-label", "Account"); hb.classList.add("in"); }
    $("acc-title").textContent = "You're in.";
    $("acc-intro").textContent = "Thanks for joining early. You'll keep your early-member status if swishline launches paid features.";
    $("acc-mail").textContent = user.email || "";
    let { data: prof } = await sb.from("profiles").select("member_no, created_at, age_confirmed, marketing_opt_in").eq("id", user.id).maybeSingle();
    // Choices made before a Google sign-in (or a link opened elsewhere) are saved now.
    const pending = store.get();
    if (prof && pending) {
      const upd = {};
      if (pending.age_ok && !prof.age_confirmed) upd.age_confirmed = true;
      if (pending.marketing_opt_in && !prof.marketing_opt_in) { upd.marketing_opt_in = true; upd.marketing_opt_in_at = new Date().toISOString(); }
      if (Object.keys(upd).length) { await sb.from("profiles").update(upd).eq("id", user.id); Object.assign(prof, upd); }
    }
    store.clear();
    if (!prof) { say(msg2, "Your account is being set up. Refresh in a moment.", true); return; }
    // Came here from a player's Follow button? Go back there now that they're signed in.
    let back = null; try { back = localStorage.getItem("sl-after-login"); localStorage.removeItem("sl-after-login"); } catch (e) {}
    if (back && /^\/[a-z0-9\-\/]*$/.test(back)) { location.replace(back); return; }
    window.dispatchEvent(new Event("sl-member"));
    $("acc-no").textContent = "#" + prof.member_no;
    document.querySelectorAll(".acc-spots").forEach(x => x.remove());
    if (prof.member_no <= FOUNDING && !document.querySelector(".acc-card .fm-badge")) {
      const b = document.createElement("div");
      b.className = "acc-fm";
      b.innerHTML = `<span class="fm-badge">★ Founding member</span><span>One of the first ${FOUNDING} people to join swishline. This badge stays on your account for good.</span>`;
      $("acc-no").closest(".acc-card").prepend(b);
      $("acc-intro").textContent = "Thanks for joining early. You're a founding member, and you'll keep your early-member status if swishline launches paid features.";
    }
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
  $("acc-out-btn").addEventListener("click", async () => { await sb.auth.signOut(); location.replace(here); });
  let armed = false;
  $("acc-del").addEventListener("click", async () => {
    const b = $("acc-del");
    if (!armed) { armed = true; b.textContent = "Click again to delete everything"; setTimeout(() => { armed = false; b.textContent = "Delete my account"; }, 6000); return; }
    b.disabled = true;
    const { error } = await sb.rpc("delete_my_account");
    if (error) { b.disabled = false; say(msg2, "Couldn't delete the account. Email swishlineapp@gmail.com and we'll do it.", true); return; }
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
