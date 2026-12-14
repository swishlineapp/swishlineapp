// Live NBA scores for swishline.app.
// Runs on Vercel, so the balldontlie API key stays secret (set BALLDONTLIE_API_KEY in Vercel's settings).
// Vercel's cache shares one answer with every visitor for 30 seconds, so balldontlie gets about 2 calls a minute.
module.exports = async (req, res) => {
  // Only plain GET /api/... requests: extra query strings would skip the shared cache and waste API calls.
  if (req.method !== "GET" || Object.keys(req.query || {}).length) {
    res.setHeader("Cache-Control", "public, s-maxage=3600");
    return res.status(400).json({ error: "bad request" });
  }
  const key = process.env.BALLDONTLIE_API_KEY;
  if (!key) {
    res.setHeader("Cache-Control", "no-store");
    return res.status(503).json({ error: "BALLDONTLIE_API_KEY is not set in Vercel", games: [] });
  }
  const dayInNY = d => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(d);
  const now = new Date();
  const days = [dayInNY(new Date(now.getTime() - 86400000)), dayInNY(now)];
  const url = "https://api.balldontlie.io/v1/games?per_page=100&" + days.map(d => "dates[]=" + d).join("&");
  try {
    const r = await fetch(url, { headers: { Authorization: key } });
    if (!r.ok) {
      res.setHeader("Cache-Control", "public, s-maxage=15");
      return res.status(502).json({ error: "balldontlie answered " + r.status, games: [] });
    }
    const body = await r.json();
    const games = (body.data || []).map(g => {
      const status = String(g.status || "");
      let state = g.status_state;
      if (!state) state = /final/i.test(status) ? "final" : (g.period || 0) > 0 ? "in_progress" : "scheduled";
      return {
        key: `${g.visitor_team.abbreviation}-${g.home_team.abbreviation}`,
        date: String(g.date || "").slice(0, 10),
        away: g.visitor_team.abbreviation, home: g.home_team.abbreviation,
        away_pts: g.visitor_team_score || 0, home_pts: g.home_team_score || 0,
        state, status, period: g.period || 0, clock: String(g.time || "").trim(),
      };
    });
    res.setHeader("Cache-Control", "public, s-maxage=30, stale-while-revalidate=30");
    return res.status(200).json({ updated: now.toISOString(), games });
  } catch (e) {
    res.setHeader("Cache-Control", "public, s-maxage=15");
    return res.status(502).json({ error: "could not reach balldontlie", games: [] });
  }
};
