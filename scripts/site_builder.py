"""
Swishline static site generator.

Turns the data model from build_data.py into real HTML pages:
  index.html                    home: tools, games, top trends, sidebar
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
from datetime import date, timedelta
from pathlib import Path

TEAM_COLORS = {
    "ATL": "#E03A3E", "BOS": "#007A33", "BKN": "#3a3a3a", "CHA": "#1D1160", "CHI": "#CE1141",
    "CLE": "#860038", "DAL": "#00538C", "DEN": "#0E2240", "DET": "#C8102E", "GSW": "#1D428A",
    "HOU": "#CE1141", "IND": "#002D62", "LAC": "#C8102E", "LAL": "#552583", "MEM": "#5D76A9",
    "MIA": "#98002E", "MIL": "#00471B", "MIN": "#0C2340", "NOP": "#0C2340", "NYK": "#F58426",
    "OKC": "#007AC1", "ORL": "#0077C0", "PHI": "#006BB6", "PHX": "#1D1160", "POR": "#E03A3E",
    "SAC": "#5A2D81", "SAS": "#6b7378", "TOR": "#CE1141", "UTA": "#002B5C", "WAS": "#002B5C",
}
MARKETS = {"pts": "Points", "reb": "Rebounds", "ast": "Assists", "fg3m": "3-pointers", "pra": "Pts+Reb+Ast"}
E = html.escape
FONTS = ("https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800"
         "&family=JetBrains+Mono:wght@500;700&display=swap")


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


def badge(team, size=""):
    return f'<span class="tb {size}" style="--tc:{color(team)}">{E(team)}</span>'


def rate_cls(h, n):
    p = 100 * h / n if n else 0
    return "hi" if p >= 80 else "mid" if p >= 60 else "lo"


def rate(hn):
    h, n = hn
    return f'<span class="rate {rate_cls(h, n)}">{h}/{n}</span>'


def streak(n):
    return f'<span class="fire">🔥 {n}</span>' if n >= 3 else (f'<span class="muted">{n}</span>' if n else '<span class="muted">–</span>')


def boxes(values, line):
    """Small coloured boxes with each game's value (oldest -> newest)."""
    return '<span class="boxes">' + "".join(
        f'<i class="{"y" if v >= line else "n"}">{v}</i>' for v in values) + "</span>"


def tip(t, fmt="short"):
    return f'<time data-t="{E(t)}" data-fmt="{fmt}">{E(t)}</time>'


def safe_json(obj):
    return json.dumps(obj, separators=(",", ":")).replace("</", "<\\/")


def nice_date(iso):
    try:
        return date.fromisoformat(iso).strftime("%A %-d %B")
    except (ValueError, TypeError):
        return iso or ""


def page(title, body, description, depth=0, active="", sidebar=""):
    root = "../" * depth
    nav = "".join(
        f'<a href="{root}{href}" class="{"on" if key == active else ""}">{label}</a>'
        for key, href, label in (("today", "", "Tonight"), ("trends", "trends/", "Trends"))
    )
    layout = f'<div class="layout"><div class="main-col">{body}</div><aside class="side-col">{sidebar}</aside></div>' \
        if sidebar else body
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{E(title)}</title>
<meta name="description" content="{E(description)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="{FONTS}" rel="stylesheet">
<link rel="stylesheet" href="{root}assets/style.css">
</head>
<body data-root="{root}">
<header class="top">
  <div class="wrap top-in">
    <a class="logo" href="{root}">
      <span class="logo-mark"><svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><circle cx="16" cy="16" r="12.5" stroke="#fff" stroke-width="2.4"/><path d="M3.5 16h25M16 3.5v25M8 8.5c3.6 3.2 3.6 11.8 0 15M24 8.5c-3.6 3.2-3.6 11.8 0 15" stroke="#fff" stroke-width="1.9" opacity=".7"/></svg></span>
      <span class="logo-txt">Swishline</span>
    </a>
    <nav class="nav">{nav}</nav>
    <div class="search">
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2"/><path d="m20 20-3.5-3.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
      <input id="q" type="search" placeholder="Search players…" autocomplete="off">
      <kbd>Ctrl K</kbd>
      <div class="results" id="results"></div>
    </div>
    <a class="btn btn-accent follow-btn" href="https://x.com/swishlineapp" target="_blank" rel="noopener">Follow on X</a>
  </div>
</header>
<main class="wrap">
{layout}
</main>
<footer class="foot">
  <div class="wrap foot-in">
    <div>
      <b>Swishline</b> · NBA player stats & hit rates<br>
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
<script>window.va = window.va || function () {{ (window.vaq = window.vaq || []).push(arguments); }};</script>
<script defer src="/_vercel/insights/script.js"></script>
</body>
</html>
"""


# --------------------------------------------------------------- components
def trends_table(trends, links, depth, show_filter=False, limit=None):
    root = "../" * depth
    rows = trends[:limit] if limit else trends
    if not rows:
        return '<div class="panel empty">No trends for this selection yet.</div>'
    chips = ""
    if show_filter:
        chips = '<div class="seg" id="tchips"><button class="on" data-k="all">All</button>' + "".join(
            f'<button data-k="{k}">{v}</button>' for k, v in MARKETS.items()) + "</div>"
    body = "".join(f"""
      <tr data-m="{t['market']}" onclick="location.href='{root}players/{links[t['player_id']]}/'">
        <td><div class="pcell">{avatar(t['name'], t['team'], 'sm')}<div><a href="{root}players/{links[t['player_id']]}/">{E(t['name'])}</a><small>{E(t['team'])} {'vs' if t['home'] else '@'} {E(t['opp'])}</small></div></div></td>
        <td><span class="mark">{t['line']}+</span> <span class="muted">{E(t['label'].lower())}</span></td>
        <td class="hs">{boxes(t.get('last10', []), t['line'])}</td>
        <td>{rate(t['l10'])}</td>
        <td class="hs">{rate(t['season'])}</td>
        <td class="num">{streak(t['streak'])}</td>
      </tr>""" for t in rows)
    return f"""{chips}<div class="panel flush tw"><table class="tbl">
      <thead><tr><th>Player</th><th>Mark</th><th class="hs">Last 10 games</th><th>L10</th><th class="hs">Season</th><th class="num">Streak</th></tr></thead>
      <tbody id="tbody">{body}</tbody></table></div>"""


def game_row(g, depth, result=None):
    root = "../" * depth
    if result:
        away_won = result["away_pts"] > result["home_pts"]
        score = lambda pts, won: f'<b class="score {"win" if won else ""}">{pts}</b>'
        return f"""<div class="grow done">
          <span class="gtime">Final</span>
          <div class="gpair">
            <div class="gside">{badge(result['away'])}<span>{E(result['away_name'])}</span>{score(result['away_pts'], away_won)}</div>
            <div class="gside">{badge(result['home'])}<span>{E(result['home_name'])}</span>{score(result['home_pts'], not away_won)}</div>
          </div></div>"""
    return f"""<a class="grow" href="{root}games/{g['slug']}/">
      <span class="gtime">{tip(g['time'], 'time')}</span>
      <div class="gpair">
        <div class="gside">{badge(g['away'])}<span>{E(g['away_name'])}</span><em>{E(g.get('away_rec', ''))}</em>{g.get('away_form', '')}</div>
        <div class="gside">{badge(g['home'])}<span>{E(g['home_name'])}</span><em>{E(g.get('home_rec', ''))}</em>{g.get('home_form', '')}</div>
      </div>
      <span class="gtr">{g['n_trends']} trend{'s' if g['n_trends'] != 1 else ''}</span>
      <span class="chev">›</span>
    </a>"""


def form_html(model, team):
    out = ""
    for x in [x for x in model["results"] if team in (x["home"], x["away"])][:5][::-1]:
        mine, theirs = (x["home_pts"], x["away_pts"]) if x["home"] == team else (x["away_pts"], x["home_pts"])
        out += f'<i class="{"w" if mine > theirs else "l"}">{"W" if mine > theirs else "L"}</i>'
    return f'<span class="form">{out}</span>' if out else ""


def sidebar(model, depth):
    root = "../" * depth
    links = model["links"]
    hot = sorted(model["trends"], key=lambda t: t["streak"], reverse=True)
    hot = [t for t in hot if t["streak"] >= 3][:6]
    hot_html = "".join(f"""
      <a class="srow" href="{root}players/{links[t['player_id']]}/">{avatar(t['name'], t['team'], 'sm')}
        <div><b>{E(t['name'])}</b><small>{t['line']}+ {E(t['label'].lower())}</small></div>
        <span class="pill fire">🔥 {t['streak']}</span></a>""" for t in hot) or '<div class="empty">No long streaks tonight.</div>'
    # Players in form: highest points average over last 5 among tonight's players
    form = []
    for p in model["players"].values():
        if p["team_id"] in model["next_game"] and len(p["log"]) >= 5:
            l5 = sum(e["pts"] for e in p["log"][:5]) / 5
            form.append((l5, p))
    form.sort(key=lambda x: -x[0])
    form_html_ = "".join(f"""
      <a class="srow" href="{root}players/{links[p['id']]}/">{avatar(p['name'], p['team'], 'sm')}
        <div><b>{E(p['name'])}</b><small>{E(p['team'])} · last 5 games</small></div>
        <span class="pill">{l5:.1f} ppg</span></a>""" for l5, p in form[:6])
    return f"""
<div class="side-card promo">
  <div class="promo-ic">𝕏</div>
  <div><b>Daily streaks on X</b><small>Tonight's best numbers, before tip-off</small></div>
  <a class="btn btn-accent wide" href="https://x.com/swishlineapp" target="_blank" rel="noopener">Follow @swishlineapp</a>
</div>
<div class="side-card"><h3>Hottest streaks</h3>{hot_html}</div>
<div class="side-card"><h3>Scoring form</h3>{form_html_ or '<div class="empty">No data yet.</div>'}</div>
<div class="side-card small muted">Marks like "25+" are stat thresholds, not bookmaker lines. Bookmaker odds are coming soon.</div>
"""


# -------------------------------------------------------------------- pages
def home_page(model):
    games, trends, links = model["games"], model["trends"], model["links"]
    for g in games:
        g["away_form"] = form_html(model, g["away"])
        g["home_form"] = form_html(model, g["home"])

    # Tool cards
    top = trends[0] if trends else None
    hot = max(trends, key=lambda t: t["streak"]) if trends else None
    gotn = max(games, key=lambda g: g["n_trends"]) if games else None
    card_trends = f"""<a class="tool" href="trends/">
        <div class="tool-h"><span>Tonight's trends</span><em><b>{len(trends)}</b> active</em></div>
        {f'''<div class="tool-p">{avatar(top['name'], top['team'], 'md')}<div><b>{E(top['name'])}</b><small>{E(top['team'])} {'vs' if top['home'] else '@'} {E(top['opp'])}</small></div></div>
        <div class="tool-m">{top['line']}+ {E(top['label'].lower())}<span class="rate {rate_cls(*top['l10'])}">{top['l10'][0]}/{top['l10'][1]}</span></div>''' if top else '<div class="empty">Trends appear after the daily update.</div>'}
      </a>"""
    card_hot = f"""<a class="tool" href="{'players/' + links[hot['player_id']] + '/' if hot else 'trends/'}">
        <div class="tool-h"><span>Hottest streak</span><em>🔥 <b>{hot['streak'] if hot else 0}</b> straight</em></div>
        {f'''<div class="tool-p">{avatar(hot['name'], hot['team'], 'md')}<div><b>{E(hot['name'])}</b><small>{hot['line']}+ {E(hot['label'].lower())}</small></div></div>
        {boxes(hot.get('last10', [])[-8:], hot['line'])}''' if hot else '<div class="empty">No streaks yet.</div>'}
      </a>"""
    card_game = f"""<a class="tool" href="{'games/' + gotn['slug'] + '/' if gotn else '#games'}">
        <div class="tool-h"><span>Game of the night</span><em><b>{gotn['n_trends'] if gotn else 0}</b> trends</em></div>
        {f'''<div class="tool-g"><div>{badge(gotn['away'], 'lg')}<small>{E(gotn.get('away_rec', ''))}</small></div><span class="at">@</span><div>{badge(gotn['home'], 'lg')}<small>{E(gotn.get('home_rec', ''))}</small></div></div>
        <div class="tool-m muted">{tip(gotn['time'])}</div>''' if gotn else '<div class="empty">No games tonight.</div>'}
      </a>"""

    # Yesterday's results
    prev = ""
    try:
        prev = (date.fromisoformat(model["slate_date"]) - timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        pass
    names = model["team_names"]
    yday = [dict(x, away_name=names.get(x["away"], x["away"]), home_name=names.get(x["home"], x["home"]))
            for x in model["results"] if x["date"] == prev]

    body = f"""
<section class="hero">
  <h1>NBA player stats and hit rates, built for props.</h1>
  <p class="muted">See how often every player clears his numbers: last 5, last 10, the season. Streaks, trends and matchups for every game tonight. Updated daily, free.</p>
</section>

<section>
  <div class="sec-h"><h2>From our tools</h2></div>
  <div class="tools">{card_trends}{card_hot}{card_game}</div>
</section>

<section id="games">
  <div class="sec-h"><div><h2>Games</h2><span class="muted sub">{E(nice_date(model['slate_date']))} · {len(games)} game{'s' if len(games) != 1 else ''}</span></div></div>
  <div class="panel flush">
    <div class="tabs" id="gtabs">
      <button data-t="y">Yesterday <small>{len(yday)}</small></button>
      <button class="on" data-t="t">Tonight <small>{len(games)}</small></button>
    </div>
    <div class="glist" data-t="t">{''.join(game_row(g, 0) for g in games) or '<div class="empty">No games scheduled.</div>'}</div>
    <div class="glist" data-t="y" hidden>{''.join(game_row(None, 0, x) for x in yday) or '<div class="empty">No games yesterday.</div>'}</div>
  </div>
</section>

<section>
  <div class="sec-h"><h2>Top trends</h2><a class="link" href="trends/">See all trends ›</a></div>
  {trends_table(trends, links, 0, limit=10)}
  <p class="note">Updated {tip(model['updated'], 'full')}.</p>
</section>
"""
    return page("Swishline · NBA player stats, hit rates & trends tonight", body,
                "Free NBA player hit rates, streaks and trends for tonight's games.", 0, "today", sidebar(model, 0))


def trends_page(model):
    body = f"""
<section class="hero small-hero">
  <h1>Tonight's trends</h1>
  <p class="muted">Players on tonight's slate who cleared the same mark in at least 8 of their last 10 games.</p>
</section>
{trends_table(model['trends'], model['links'], 1, show_filter=True)}
<p class="note">Updated {tip(model['updated'], 'full')}. Marks like "25+" are stat thresholds, not bookmaker lines.</p>
"""
    return page("Tonight's NBA trends · Swishline", body,
                "NBA players on tonight's slate with the most consistent hit rates.", 1, "trends", sidebar(model, 1))


def player_page(pl, model):
    log, team = pl["log"], pl["team"]
    nxt = model["next_game"].get(pl["team_id"])
    n = len(log)

    def avg(key):
        vals = [e["pts"] + e["reb"] + e["ast"] for e in log] if key == "pra" else [e[key] for e in log]
        return round(sum(vals) / len(vals), 1) if vals else 0

    tiles = "".join(f'<div class="tile"><span>{lbl}</span><b>{val}</b></div>' for lbl, val in (
        ("Games", n), ("Minutes", avg("min")), ("Points", avg("pts")), ("Rebounds", avg("reb")),
        ("Assists", avg("ast")), ("3PM", avg("fg3m")), ("PRA", avg("pra"))))
    next_html = ""
    if nxt:
        next_html = f'<a class="next" href="../../games/{nxt["slug"]}/"><span class="muted">Next game</span> {"vs" if nxt["home"] else "@"} {badge(nxt["opp"])} {tip(nxt["time"])} ›</a>'
    rows = "".join(f"""<tr><td>{E(e['d'][5:].replace('-', '/'))}</td><td>{'vs' if e['home'] else '@'} {badge(e['opp'])}</td>
        <td class="num">{e['min']}</td><td class="num">{e['pts']}</td><td class="num">{e['reb']}</td>
        <td class="num">{e['ast']}</td><td class="num">{e['fg3m']}</td><td class="num">{e['pts'] + e['reb'] + e['ast']}</td></tr>""" for e in log[:15])
    data = {"name": pl["name"], "log": [[e["d"], e["opp"], 1 if e["home"] else 0, e["min"], e["pts"], e["reb"], e["ast"], e["fg3m"]] for e in log]}
    body = f"""
<div class="crumbs"><a href="../../">Tonight</a> › Players › {E(pl['name'])}</div>
<section class="panel phead">
  {avatar(pl['name'], team, 'lg')}
  <div class="pinfo">
    <h1>{E(pl['name'])}</h1>
    <div class="pmeta">{badge(team)} <span>{E(model['team_names'].get(team, team))}</span>{(' · ' + E(pl['pos'])) if pl.get('pos') else ''}</div>
    {next_html}
  </div>
</section>
<div class="tiles">{tiles}</div>

<section>
  <div class="sec-h"><h2>Hit rates</h2></div>
  <div class="panel">
    <div class="controls">
      <div class="seg" id="pchips"></div>
      <div class="linebox"><span>Over</span><button id="minus" aria-label="Lower">−</button><input id="line" type="number" step="0.5" min="0"><button id="plus" aria-label="Raise">+</button></div>
    </div>
    <div class="rates" id="rates"></div>
    <div class="chart" id="chart"></div>
    <p class="note">Last 20 games, oldest on the left. Green = cleared the line.</p>
  </div>
  <div class="panel flush tw" style="margin-top:14px"><table class="tbl">
    <thead><tr><th>Market</th><th>Line</th><th>L5</th><th>L10</th><th>L20</th><th>Season</th></tr></thead>
    <tbody id="matrix"></tbody></table></div>
</section>

<section>
  <div class="sec-h"><h2>Game log</h2></div>
  <div class="panel flush tw"><table class="tbl">
    <thead><tr><th>Date</th><th>Opponent</th><th class="num">MIN</th><th class="num">PTS</th><th class="num">REB</th><th class="num">AST</th><th class="num">3PM</th><th class="num">PRA</th></tr></thead>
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
            <td class="num">{l10(p, 'min')}</td><td class="num">{l10(p, 'pts')}</td><td class="num">{l10(p, 'reb')}</td>
            <td class="num">{l10(p, 'ast')}</td><td class="num hs">{l10(p, 'fg3m')}</td></tr>""" for p in pls[:9])
        return f"""<div><div class="sec-h"><h2>{badge(team)} {E(model['team_names'].get(team, team))}</h2><span class="muted sub">Last 10 avg</span></div>
          <div class="panel flush tw"><table class="tbl"><thead><tr><th>Player</th><th class="num">MIN</th><th class="num">PTS</th><th class="num">REB</th><th class="num">AST</th><th class="num hs">3PM</th></tr></thead>
          <tbody>{rows or '<tr><td colspan="6" class="muted">No data yet</td></tr>'}</tbody></table></div></div>"""

    h2h = [x for x in model["results"] if {x["home"], x["away"]} == {g["home"], g["away"]}]
    h2h_html = "".join(
        f'<div class="h2h"><span class="muted">{E(x["date"][5:].replace("-", "/"))}</span><span>{badge(x["away"])} <b>{x["away_pts"]}</b> – <b>{x["home_pts"]}</b> {badge(x["home"])}</span></div>'
        for x in h2h) or '<div class="empty">First meeting this season.</div>'

    body = f"""
<div class="crumbs"><a href="../../">Tonight</a> › Games › {E(g['away'])} @ {E(g['home'])}</div>
<section class="panel mhead">
  <div class="mteam">{badge(g['away'], 'xl')}<b>{E(g['away_name'])}</b><span class="muted">{E(g.get('away_rec', ''))}</span>{form_html(model, g['away'])}</div>
  <div class="mmid"><span class="at">@</span>{tip(g['time'])}</div>
  <div class="mteam">{badge(g['home'], 'xl')}<b>{E(g['home_name'])}</b><span class="muted">{E(g.get('home_rec', ''))}</span>{form_html(model, g['home'])}</div>
</section>
<section>
  <div class="sec-h"><h2>Trends in this game</h2></div>
  {trends_table(trends, links, 2)}
</section>
<section class="two">{roster(g['away_id'], g['away'])}{roster(g['home_id'], g['home'])}</section>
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
