"""
Swishline static site generator.

Turns the data model from build_data.py into real HTML pages:
  index.html                    home: tonight's games + top trends
  trends/index.html             full trends board
  players/<slug>/index.html     one page per player
  games/<slug>/index.html       one page per game on tonight's slate
  data/players.json             search index used by the search box
"""
import html
import json
import re
import shutil
import unicodedata
from pathlib import Path

TEAM_COLORS = {
    "ATL": "#E03A3E", "BOS": "#007A33", "BKN": "#2b2b2b", "CHA": "#1D1160", "CHI": "#CE1141",
    "CLE": "#860038", "DAL": "#00538C", "DEN": "#0E2240", "DET": "#C8102E", "GSW": "#1D428A",
    "HOU": "#CE1141", "IND": "#002D62", "LAC": "#C8102E", "LAL": "#552583", "MEM": "#5D76A9",
    "MIA": "#98002E", "MIL": "#00471B", "MIN": "#0C2340", "NOP": "#0C2340", "NYK": "#F58426",
    "OKC": "#007AC1", "ORL": "#0077C0", "PHI": "#006BB6", "PHX": "#1D1160", "POR": "#E03A3E",
    "SAC": "#5A2D81", "SAS": "#6b7378", "TOR": "#CE1141", "UTA": "#002B5C", "WAS": "#002B5C",
}
MARKETS = {"pts": "Points", "reb": "Rebounds", "ast": "Assists", "fg3m": "3-pointers", "pra": "Pts+Reb+Ast"}
E = html.escape


# ------------------------------------------------------------------ helpers
def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "player"


def color(team):
    return TEAM_COLORS.get(team, "#3a4352")


def initials(name):
    parts = [p for p in re.split(r"[\s\-]+", name) if p]
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper() if parts else "?"


def avatar(name, team, size="md"):
    return f'<span class="av av-{size}" style="--tc:{color(team)}">{E(initials(name))}</span>'


def badge(team):
    return f'<span class="tb" style="--tc:{color(team)}">{E(team)}</span>'


def rate_cls(h, n):
    p = 100 * h / n if n else 0
    return "hi" if p >= 80 else "mid" if p >= 60 else "lo"


def rate(hn):
    h, n = hn
    return f'<span class="rate {rate_cls(h, n)}">{h}/{n}</span>'


def streak(n):
    return f'<span class="fire">🔥{n}</span>' if n >= 3 else (str(n) if n else "–")


def tip(t):
    return f'<time data-t="{E(t)}">{E(t)}</time>'


def safe_json(obj):
    return json.dumps(obj, separators=(",", ":")).replace("</", "<\\/")


def page(title, body, description, depth=0, active=""):
    root = "../" * depth
    nav = "".join(
        f'<a href="{root}{href}" class="{"on" if key == active else ""}">{label}</a>'
        for key, href, label in (("today", "", "Tonight"), ("trends", "trends/", "Trends"))
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{E(title)}</title>
<meta name="description" content="{E(description)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600;700&family=Barlow+Condensed:wght@600;700;800&family=JetBrains+Mono:wght@500;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{root}assets/style.css">
</head>
<body data-root="{root}">
<header class="top">
  <div class="wrap top-in">
    <a class="logo" href="{root}">
      <svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><circle cx="16" cy="16" r="13.5" stroke="#ff6b1a" stroke-width="2.6"/><path d="M2.5 16h27M16 2.5v27M7 9c4 3 4 11 0 14M25 9c-4 3-4 11 0 14" stroke="#ff6b1a" stroke-width="2" opacity=".55"/></svg>
      <span>SWISHLINE</span>
    </a>
    <nav class="nav">{nav}</nav>
    <div class="search">
      <input id="q" type="search" placeholder="Search players…" autocomplete="off">
      <div class="results" id="results"></div>
    </div>
  </div>
</header>
<main class="wrap">
{body}
</main>
<footer class="foot">
  <div class="wrap foot-in">
    <div>
      <b>SWISHLINE</b> · NBA stats & hit rates<br>
      <span class="muted">Stats and research only. Not betting advice. Swishline does not take bets. Past results don't predict future ones.</span>
    </div>
    <div class="foot-links">
      <a href="https://x.com/swishlineapp" target="_blank" rel="noopener">X</a>
      <a href="https://www.tiktok.com/@swishlineapp" target="_blank" rel="noopener">TikTok</a>
      <a href="https://www.instagram.com/swishlineapp" target="_blank" rel="noopener">Instagram</a>
      <span class="age">18+</span>
    </div>
  </div>
</footer>
<script src="{root}assets/app.js"></script>
</body>
</html>
"""


# --------------------------------------------------------------- components
def trends_table(trends, links, depth, show_filter=False, limit=None):
    root = "../" * depth
    rows = trends[:limit] if limit else trends
    if not rows:
        return '<div class="empty">No trends for this selection yet.</div>'
    chips = ""
    if show_filter:
        chips = '<div class="chips" id="tchips">' + '<button class="chip on" data-k="all">All</button>' + "".join(
            f'<button class="chip" data-k="{k}">{v}</button>' for k, v in MARKETS.items()) + "</div>"
    body = "".join(f"""
      <tr data-m="{t['market']}" onclick="location.href='{root}players/{links[t['player_id']]}/'">
        <td><div class="pcell">{avatar(t['name'], t['team'], 'sm')}<div><a href="{root}players/{links[t['player_id']]}/">{E(t['name'])}</a><small>{E(t['team'])} {'vs' if t['home'] else '@'} {E(t['opp'])}</small></div></div></td>
        <td><b>{t['line']}+</b> {E(t['label'].lower())}</td>
        <td>{rate(t['l5'])}</td><td>{rate(t['l10'])}</td>
        <td class="hs">{rate(t['l20'])}</td><td class="hs">{rate(t['season'])}</td>
        <td class="hs mono">{t['avg10']}</td><td class="mono">{streak(t['streak'])}</td>
      </tr>""" for t in rows)
    return f"""{chips}<div class="panel tw"><table class="tbl">
      <thead><tr><th>Player</th><th>Mark</th><th>L5</th><th>L10</th><th class="hs">L20</th><th class="hs">Season</th><th class="hs">Avg L10</th><th>Streak</th></tr></thead>
      <tbody id="tbody">{body}</tbody></table></div>"""


def game_card(g, depth):
    root = "../" * depth
    return f"""<a class="gcard" href="{root}games/{g['slug']}/">
      <div class="gteams">
        <div class="gt">{badge(g['away'])}<span>{E(g['away_name'])}</span><em>{E(g.get('away_rec', ''))}</em></div>
        <div class="gt">{badge(g['home'])}<span>{E(g['home_name'])}</span><em>{E(g.get('home_rec', ''))}</em></div>
      </div>
      <div class="gmeta">{tip(g['time'])}<span class="gtr">{g['n_trends']} trend{'s' if g['n_trends'] != 1 else ''} →</span></div>
    </a>"""


# -------------------------------------------------------------------- pages
def home_page(model):
    games = model["games"]
    trends = model["trends"]
    links = model["links"]
    hot = sorted(trends, key=lambda t: t["streak"], reverse=True)[:8]
    date = model["slate_date"] or ""
    hot_html = "".join(f"""
      <a class="hot" href="players/{links[t['player_id']]}/">{avatar(t['name'], t['team'], 'sm')}
        <div><b>{E(t['name'])}</b><small>{t['line']}+ {E(t['label'].lower())} in {t['streak']} straight</small></div>
        <span class="fire big">🔥{t['streak']}</span></a>""" for t in hot if t["streak"] >= 3)
    body = f"""
<section class="head">
  <div>
    <div class="eyebrow">Tonight · <span data-date="{E(date)}">{E(date)}</span> · {len(games)} game{'s' if len(games) != 1 else ''}</div>
    <h1>Who's clearing the line tonight?</h1>
    <p class="muted">Hit rates, streaks and trends for every player on the slate. Updated daily. Free.</p>
  </div>
</section>
<section>
  <div class="sec-h"><h2>Games</h2></div>
  <div class="games">{''.join(game_card(g, 0) for g in games) or '<div class="empty">No games scheduled.</div>'}</div>
</section>
<section class="two">
  <div>
    <div class="sec-h"><h2>Top trends</h2><a href="trends/">All trends →</a></div>
    {trends_table(trends, links, 0, limit=10)}
  </div>
  <aside>
    <div class="sec-h"><h2>Hottest streaks</h2></div>
    <div class="panel hots">{hot_html or '<div class="empty">No long streaks tonight.</div>'}</div>
  </aside>
</section>
<p class="note">Updated <time data-t="{E(model['updated'])}" data-fmt="full">{E(model['updated'])}</time>. Marks like "25+" are stat thresholds, not bookmaker lines.</p>
"""
    return page("Swishline · NBA player hit rates, streaks & trends tonight", body,
                "Free NBA player hit rates, streaks and trends for tonight's games.", 0, "today")


def trends_page(model):
    body = f"""
<section class="head"><div>
  <div class="eyebrow">Trends · <span data-date="{E(model['slate_date'] or '')}">{E(model['slate_date'] or '')}</span></div>
  <h1>Tonight's trends</h1>
  <p class="muted">Players on tonight's slate who cleared the same mark in at least 8 of their last 10 games.</p>
</div></section>
{trends_table(model['trends'], model['links'], 1, show_filter=True)}
<p class="note">Marks like "25+" are stat thresholds, not bookmaker lines.</p>
"""
    return page("Tonight's NBA trends · Swishline", body, "NBA players on tonight's slate with the most consistent hit rates.", 1, "trends")


def player_page(pl, model):
    log = pl["log"]
    team = pl["team"]
    nxt = model["next_game"].get(pl["team_id"])
    n = len(log)

    def avg(key, k=None):
        sub = log[:k] if k else log
        if key == "pra":
            vals = [e["pts"] + e["reb"] + e["ast"] for e in sub]
        else:
            vals = [e[key] for e in sub]
        return round(sum(vals) / len(vals), 1) if vals else 0

    tiles = "".join(f'<div class="tile"><span>{lbl}</span><b>{val}</b></div>' for lbl, val in (
        ("GP", n), ("MIN", avg("min")), ("PTS", avg("pts")), ("REB", avg("reb")),
        ("AST", avg("ast")), ("3PM", avg("fg3m")), ("PRA", avg("pra"))))
    next_html = ""
    if nxt:
        next_html = f'<a class="next" href="../../games/{nxt["slug"]}/">Next: {"vs" if nxt["home"] else "@"} {badge(nxt["opp"])} {tip(nxt["time"])} →</a>'
    rows = "".join(f"""<tr><td>{E(e['d'][5:].replace('-', '/'))}</td><td>{'vs' if e['home'] else '@'} {E(e['opp'])}</td>
        <td class="mono">{e['min']}</td><td class="mono">{e['pts']}</td><td class="mono">{e['reb']}</td>
        <td class="mono">{e['ast']}</td><td class="mono">{e['fg3m']}</td><td class="mono">{e['pts'] + e['reb'] + e['ast']}</td></tr>""" for e in log[:15])
    data = {"name": pl["name"], "log": [[e["d"], e["opp"], 1 if e["home"] else 0, e["min"], e["pts"], e["reb"], e["ast"], e["fg3m"]] for e in log]}
    body = f"""
<div class="crumbs"><a href="../../">Tonight</a> / Players / {E(pl['name'])}</div>
<section class="phead">
  {avatar(pl['name'], team, 'lg')}
  <div class="pinfo">
    <h1>{E(pl['name'])}</h1>
    <div class="muted">{badge(team)} {E(pl.get('pos') or '')} · {n} games this season</div>
    {next_html}
  </div>
</section>
<div class="tiles">{tiles}</div>

<section>
  <div class="sec-h"><h2>Hit rates</h2></div>
  <div class="panel">
    <div class="controls">
      <div class="chips" id="pchips"></div>
      <div class="linebox"><span>Over</span><button id="minus" aria-label="Lower">−</button><input id="line" type="number" step="0.5" min="0"><button id="plus" aria-label="Raise">+</button></div>
    </div>
    <div class="rates" id="rates"></div>
    <div class="chart" id="chart"></div>
    <p class="note">Last 20 games, oldest on the left. Green = cleared the line.</p>
  </div>
  <div class="panel tw" style="margin-top:14px"><table class="tbl compact">
    <thead><tr><th>Market</th><th>Line</th><th>L5</th><th>L10</th><th>L20</th><th>Season</th></tr></thead>
    <tbody id="matrix"></tbody></table></div>
</section>

<section>
  <div class="sec-h"><h2>Game log</h2></div>
  <div class="panel tw"><table class="tbl compact">
    <thead><tr><th>Date</th><th>Opp</th><th>MIN</th><th>PTS</th><th>REB</th><th>AST</th><th>3PM</th><th>PRA</th></tr></thead>
    <tbody>{rows}</tbody></table></div>
</section>
<script id="pdata" type="application/json">{safe_json(data)}</script>
"""
    return page(f"{pl['name']} stats, hit rates & game log · Swishline", body,
                f"{pl['name']} ({team}) hit rates for points, rebounds, assists and threes, plus full game log.", 2)


def game_page(g, model):
    links = model["links"]
    trends = [t for t in model["trends"] if t["team"] in (g["home"], g["away"])]

    def roster(team_id, team):
        pls = [p for p in model["players"].values() if p["team_id"] == team_id and len(p["log"]) >= 3]
        def l10(p, k):
            sub = p["log"][:10]
            return round(sum(e[k] for e in sub) / len(sub), 1)
        pls.sort(key=lambda p: l10(p, "min"), reverse=True)
        rows = "".join(f"""<tr onclick="location.href='../../players/{links[p['id']]}/'">
            <td><div class="pcell">{avatar(p['name'], team, 'sm')}<a href="../../players/{links[p['id']]}/">{E(p['name'])}</a></div></td>
            <td class="mono">{l10(p, 'min')}</td><td class="mono">{l10(p, 'pts')}</td><td class="mono">{l10(p, 'reb')}</td>
            <td class="mono">{l10(p, 'ast')}</td><td class="mono hs">{l10(p, 'fg3m')}</td></tr>""" for p in pls[:9])
        return f"""<div><div class="sec-h"><h2>{badge(team)} {E(model['team_names'].get(team, team))}</h2><span class="muted">Last 10 avg</span></div>
          <div class="panel tw"><table class="tbl compact"><thead><tr><th>Player</th><th>MIN</th><th>PTS</th><th>REB</th><th>AST</th><th class="hs">3PM</th></tr></thead>
          <tbody>{rows or '<tr><td colspan="6" class="muted">No data yet</td></tr>'}</tbody></table></div></div>"""

    h2h = [x for x in model["results"] if {x["home"], x["away"]} == {g["home"], g["away"]}]
    h2h_html = "".join(f'<div class="h2h"><span>{E(x["date"][5:].replace("-", "/"))}</span><span>{badge(x["away"])} {x["away_pts"]} – {x["home_pts"]} {badge(x["home"])}</span></div>' for x in h2h) \
        or '<div class="empty">First meeting this season.</div>'

    def form(team):
        res = [x for x in model["results"] if team in (x["home"], x["away"])][:5]
        out = ""
        for x in res:
            mine, theirs = (x["home_pts"], x["away_pts"]) if x["home"] == team else (x["away_pts"], x["home_pts"])
            out += f'<span class="wl {"w" if mine > theirs else "l"}">{"W" if mine > theirs else "L"}</span>'
        return out

    body = f"""
<div class="crumbs"><a href="../../">Tonight</a> / Games / {E(g['away'])} @ {E(g['home'])}</div>
<section class="mhead panel">
  <div class="mteam">{badge(g['away'])}<b>{E(g['away_name'])}</b><span class="muted">{E(g.get('away_rec', ''))}</span><div class="form">{form(g['away'])}</div></div>
  <div class="mmid"><span class="at">@</span>{tip(g['time'])}</div>
  <div class="mteam">{badge(g['home'])}<b>{E(g['home_name'])}</b><span class="muted">{E(g.get('home_rec', ''))}</span><div class="form">{form(g['home'])}</div></div>
</section>
<section>
  <div class="sec-h"><h2>Trends in this game</h2></div>
  {trends_table(trends, links, 2)}
</section>
<section class="two even">{roster(g['away_id'], g['away'])}{roster(g['home_id'], g['home'])}</section>
<section>
  <div class="sec-h"><h2>Head to head this season</h2></div>
  <div class="panel">{h2h_html}</div>
</section>
"""
    return page(f"{g['away_name']} @ {g['home_name']}: player trends & stats · Swishline", body,
                f"Player hit rates, trends and head-to-head for {g['away_name']} at {g['home_name']}.", 2)


# --------------------------------------------------------------------- write
def write_site(model, root: Path):
    for folder in ("players", "games", "trends", "data/p"):
        p = root / folder
        if p.exists():
            shutil.rmtree(p)
    (root / "data").mkdir(exist_ok=True)

    def w(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    w(root / "index.html", home_page(model))
    w(root / "trends" / "index.html", trends_page(model))
    for pid, pl in model["players"].items():
        w(root / "players" / model["links"][pid] / "index.html", player_page(pl, model))
    for g in model["games"]:
        w(root / "games" / g["slug"] / "index.html", game_page(g, model))

    index = [{"name": p["name"], "team": p["team"], "slug": model["links"][pid],
              "min": round(sum(e["min"] for e in p["log"][:10]) / len(p["log"][:10]), 1),
              "pts": round(sum(e["pts"] for e in p["log"]) / len(p["log"]), 1)}
             for pid, p in model["players"].items()]
    index.sort(key=lambda x: -x["min"])
    w(root / "data" / "players.json", json.dumps({"updated": model["updated"], "players": index}, separators=(",", ":")))
    w(root / "data" / "trends.json", json.dumps({"updated": model["updated"], "slate_date": model["slate_date"],
                                                 "trends": model["trends"]}, separators=(",", ":")))
