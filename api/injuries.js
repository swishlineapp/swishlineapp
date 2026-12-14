// Latest NBA injury report for swishline.app, cached for 5 minutes for all visitors.
// Uses the same BALLDONTLIE_API_KEY as the live scores.
module.exports = async (req, res) => {
  // Only plain GET /api/... requests: extra query strings would skip the shared cache and waste API calls.
  if (req.method !== "GET" || Object.keys(req.query || {}).length) {
    res.setHeader("Cache-Control", "public, s-maxage=3600");
    return res.status(400).json({ error: "bad request" });
  }
  const key = process.env.BALLDONTLIE_API_KEY;
  if (!key) {
    res.setHeader("Cache-Control", "no-store");
    return res.status(503).json({ error: "BALLDONTLIE_API_KEY is not set", inj: {} });
  }
  const inj = {};
  let cursor = null;
  try {
    for (let page = 0; page < 6; page++) {
      const url = "https://api.balldontlie.io/v1/player_injuries?per_page=100" + (cursor ? "&cursor=" + encodeURIComponent(cursor) : "");
      const r = await fetch(url, { headers: { Authorization: key } });
      if (!r.ok) throw new Error("balldontlie answered " + r.status);
      const body = await r.json();
      for (const row of body.data || []) {
        const pid = row.player && row.player.id;
        const status = String(row.status || "").trim();
        if (!pid || !status || /^(available|active)$/i.test(status)) continue;
        inj[pid] = { s: status, r: String(row.return_date || "").trim() };
      }
      cursor = body.meta && body.meta.next_cursor;
      if (!cursor) break;
    }
  } catch (e) {
    res.setHeader("Cache-Control", "public, s-maxage=60");
    return res.status(502).json({ error: "could not load injuries", inj: {} });
  }
  res.setHeader("Cache-Control", "public, s-maxage=300, stale-while-revalidate=300");
  return res.status(200).json({ updated: new Date().toISOString(), inj });
};
