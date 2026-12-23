// Link-preview picture for a player page (what Discord, X, WhatsApp, iMessage show when someone shares a link).
// GET /api/og?p=<player-slug>  ->  1200x630 PNG with the player's season averages and last 10 games.
// Built from data/p/<slug>.json, which the site build writes, so it is always as fresh as the site.
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");
const FONT_500 = fs.readFileSync(path.join(__dirname, "_og", "dm-sans-500.ttf"));
const FONT_800 = fs.readFileSync(path.join(__dirname, "_og", "dm-sans-800.ttf"));
const WORDMARK = "data:image/png;base64," + fs.readFileSync(path.join(__dirname, "_og", "wordmark.png")).toString("base64");

const h = (type, style, children) => ({ type, props: { style, children } });
const round1 = (x) => (Math.round(x * 10) / 10).toFixed(1);

function card(p) {
  const games = (p.log || []).filter((r) => r[3] > 0); // newest first: [date, opp, home, min, pts, reb, ast, fg3m]
  const n = games.length;
  const avg = (i) => (n ? games.reduce((s, r) => s + r[i], 0) / n : 0);
  const last10 = games.slice(0, 10).reverse(); // oldest on the left
  const maxPts = Math.max(10, ...last10.map((r) => r[4]));
  const season = avg(4);
  const tc = /^#[0-9a-f]{6}$/i.test(p.c || "") ? p.c : "#6D3BFF";

  const tile = (label, value) =>
    h("div", { display: "flex", flexDirection: "column", padding: "18px 26px", background: "#1A1A24", border: "1px solid #2A2A38", borderRadius: 22, marginRight: 16, minWidth: 150 }, [
      h("div", { fontSize: 24, color: "#9C9AAE", fontWeight: 500 }, label),
      h("div", { fontSize: 58, color: "#FFFFFF", fontWeight: 800, lineHeight: 1.05 }, value),
    ]);

  const bars = last10.map((r) =>
    h("div", { display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "flex-end", width: 42, marginRight: 10, height: 230 }, [
      h("div", { fontSize: 20, color: "#FFFFFF", fontWeight: 800, marginBottom: 6 }, String(r[4])),
      h("div", { width: 42, height: Math.max(8, Math.round((r[4] / maxPts) * 170)), borderRadius: 8, background: r[4] >= season ? "#8B66FF" : "#3A3A4C" }, ""),
    ])
  );

  return h("div", { width: 1200, height: 630, display: "flex", flexDirection: "column", padding: "48px 60px", background: "linear-gradient(135deg, #0E0E14 0%, #0E0E14 55%, #3B1E9E 100%)", fontFamily: "DM Sans", color: "#FFFFFF" }, [
    h("div", { display: "flex", alignItems: "center", justifyContent: "space-between" }, [
      { type: "img", props: { src: WORDMARK, width: 204, height: 49 } },
      h("div", { fontSize: 24, color: "#B9A6FF", fontWeight: 500 }, "Free NBA stats · swishline.app"),
    ]),
    h("div", { display: "flex", alignItems: "center", marginTop: 34 }, [
      h("div", { width: 104, height: 104, borderRadius: 52, background: tc, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 48, fontWeight: 800, marginRight: 28 }, String(p.num || "")),
      h("div", { display: "flex", flexDirection: "column" }, [
        h("div", { fontSize: n && p.n.length > 20 ? 56 : 66, fontWeight: 800, lineHeight: 1.05 }, p.n),
        h("div", { fontSize: 26, color: "#9C9AAE", fontWeight: 500, marginTop: 6 }, `${p.t}${p.pos ? " · " + p.pos : ""} · ${n} game${n === 1 ? "" : "s"} this season`),
      ]),
    ]),
    h("div", { display: "flex", marginTop: 38, alignItems: "flex-end", justifyContent: "space-between" }, [
      h("div", { display: "flex", flexDirection: "column" }, [
        h("div", { fontSize: 22, color: "#9C9AAE", fontWeight: 500, marginBottom: 10 }, "Season averages"),
        h("div", { display: "flex" }, [tile("PTS", round1(avg(4))), tile("REB", round1(avg(5))), tile("AST", round1(avg(6)))]),
      ]),
      h("div", { display: "flex", flexDirection: "column" }, [
        h("div", { fontSize: 22, color: "#9C9AAE", fontWeight: 500, marginBottom: 4 }, "Points, last 10 games"),
        h("div", { display: "flex", alignItems: "flex-end" }, bars),
      ]),
    ]),
  ]);
}

module.exports = async (req, res) => {
  const slug = String((req.query && req.query.p) || "");
  let p = null;
  if (/^[a-z0-9-]{1,80}$/.test(slug)) {
    try { p = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "p", slug + ".json"), "utf8")); } catch (e) { p = null; }
  }
  if (!p || !p.n) {
    // unknown player: send the normal site picture
    res.setHeader("Cache-Control", "public, s-maxage=86400");
    res.statusCode = 302;
    res.setHeader("Location", "/assets/brand/og-image.png");
    return res.end();
  }
  try {
    const { ImageResponse } = await import("@vercel/og");
    const img = new ImageResponse(card(p), {
      width: 1200, height: 630,
      fonts: [{ name: "DM Sans", data: FONT_500, weight: 500, style: "normal" }, { name: "DM Sans", data: FONT_800, weight: 800, style: "normal" }],
    });
    const buf = Buffer.from(await img.arrayBuffer());
    res.setHeader("Content-Type", "image/png");
    res.setHeader("Cache-Control", "public, s-maxage=21600, stale-while-revalidate=86400");
    res.statusCode = 200;
    return res.end(buf);
  } catch (e) {
    res.setHeader("Cache-Control", "no-store");
    res.statusCode = 302;
    res.setHeader("Location", "/assets/brand/og-image.png");
    return res.end();
  }
};

module.exports.card = card;
