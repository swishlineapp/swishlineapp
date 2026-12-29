"""
swishline static site generator.

Turns the data model from build_data.py into real HTML pages:
  index.html                    home: scores ticker, lead streak, top trends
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
    "ATL": "#E03A3E", "BOS": "#007A33", "BKN": "#2b2b2b", "CHA": "#1D1160", "CHI": "#CE1141",
    "CLE": "#860038", "DAL": "#00538C", "DEN": "#0E2240", "DET": "#C8102E", "GSW": "#1D428A",
    "HOU": "#CE1141", "IND": "#002D62", "LAC": "#C8102E", "LAL": "#552583", "MEM": "#5D76A9",
    "MIA": "#98002E", "MIL": "#00471B", "MIN": "#0C2340", "NOP": "#0C2340", "NYK": "#F58426",
    "OKC": "#007AC1", "ORL": "#0077C0", "PHI": "#006BB6", "PHX": "#1D1160", "POR": "#E03A3E",
    "SAC": "#5A2D81", "SAS": "#6b7378", "TOR": "#CE1141", "UTA": "#002B5C", "WAS": "#002B5C",
}
MARKETS = {"pts": "POINTS", "reb": "REBOUNDS", "ast": "ASSISTS", "fg3m": "3-POINTERS", "pra": "PTS+REB+AST",
           "dd": "DOUBLE-DOUBLE", "td": "TRIPLE-DOUBLE"}
YESNO = ("dd", "td")


def mark_text(t):
    """'25+ POINTS', 'OVER 24.5 POINTS' (near the line), or 'DOUBLE-DOUBLE'."""
    if t["market"] in YESNO:
        return E(t["label"])
    if t.get("kind") == "near":
        return f"OVER {t['line']} {E(t['label'])}"
    return f"{t['line']}+ {E(t['label'])}"


INJ_SHORT = {"out": "OUT", "doubtful": "DOUBTFUL", "questionable": "QUESTIONABLE", "probable": "PROBABLE",
             "day-to-day": "DAY-TO-DAY", "day to day": "DAY-TO-DAY"}


def inj_pill(status, ret=""):
    st = (status or "").strip()
    if not st:
        return ""
    label = INJ_SHORT.get(st.lower(), st.upper())
    cls = "out" if label == "OUT" else "q"
    extra = f" · back {E(short_day(ret))}" if ret and label == "OUT" else ""
    return f'<span class="inj {cls}" title="Injury report: {E(st)}">{E(label)}{extra}</span>'
E = html.escape

WORD = '<span class="word"><span class="sw">swish</span><span class="ln">line</span></span>'


def logo(root, footer=False):
    """Text-only wordmark (swish in violet, line in ink / white)."""
    return WORD


# ------------------------------------------------------------------ helpers
def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "player"


# Second colours, all dark enough for white text. Used when two teams' main colours look alike.
TEAM_ALT = {
    "ATL": "#26282A", "BOS": "#000000", "BKN": "#707780", "CHA": "#00788C", "CHI": "#000000",
    "CLE": "#041E42", "DAL": "#5b6770", "DEN": "#8B2131", "DET": "#1D42BA", "GSW": "#9A6F00",
    "HOU": "#000000", "IND": "#9A6A00", "LAC": "#1D428A", "LAL": "#9A6F00", "MEM": "#12173F",
    "MIA": "#000000", "MIL": "#7A6340", "MIN": "#236192", "NOP": "#85714D", "NYK": "#006BB6",
    "OKC": "#D8401F", "ORL": "#000000", "PHI": "#C8102E", "PHX": "#D55A1E", "POR": "#000000",
    "SAC": "#63727A", "SAS": "#000000", "TOR": "#000000", "UTA": "#5B2B82", "WAS": "#C8102E",
}
_COLOR_OVERRIDE = {}


def accounts_cfg():
    """Accounts are built but only switched on when scripts/accounts.json says so (and Supabase is set up)."""
    try:
        cfg = json.loads((Path(__file__).parent / "accounts.json").read_text())
    except (OSError, ValueError):
        return {"enabled": False}
    ok = cfg.get("enabled") and cfg.get("supabase_url") and cfg.get("supabase_anon_key")
    return cfg if ok else {**cfg, "enabled": False}


def color(team):
    return _COLOR_OVERRIDE.get(team) or TEAM_COLORS.get(team, "#3a4352")


def _cdist(a, b):
    """Perceived distance between two hex colours (the 'redmean' formula)."""
    r1, g1, b1 = (int(a[i:i + 2], 16) for i in (1, 3, 5))
    r2, g2, b2 = (int(b[i:i + 2], 16) for i in (1, 3, 5))
    rm = (r1 + r2) / 2
    return ((2 + rm / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + (2 + (255 - rm) / 256) * (b1 - b2) ** 2) ** 0.5


def pair_colors(away, home):
    """Colours for a matchup. If the main colours look alike, the home team (or else the away team)
    switches to its second colour, whichever pair is easiest to tell apart."""
    pa, ph = TEAM_COLORS.get(away, "#3a4352"), TEAM_COLORS.get(home, "#3a4352")
    if _cdist(pa, ph) >= 120:
        return pa, ph
    options = [(pa, TEAM_ALT.get(home, ph)), (TEAM_ALT.get(away, pa), ph), (pa, ph)]
    return max(options, key=lambda o: _cdist(*o) + (1 if o[0] == pa else 0))


def use_game_colors(away, home):
    ca, ch = pair_colors(away, home)
    _COLOR_OVERRIDE.clear()
    if ca != TEAM_COLORS.get(away):
        _COLOR_OVERRIDE[away] = ca
    if ch != TEAM_COLORS.get(home):
        _COLOR_OVERRIDE[home] = ch


def initials(name):
    parts = [p for p in re.split(r"[\s\-]+", name) if p]
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper() if parts else "?"


PHOTOS = {}   # player name -> (slug, credit) for free Wikimedia photos that passed review (see load_photos)


def load_photos(root):
    """Photos from scripts/fetch_photos.py, only those checked by eye (data/photos_ok.json)."""
    PHOTOS.clear()
    try:
        db = json.loads((root / "data" / "photos.json").read_text(encoding="utf-8"))
        ok = set(json.loads((root / "data" / "photos_ok.json").read_text(encoding="utf-8")))
    except Exception:
        return
    seen = {}
    for slug, rec in db.items():
        if slug in ok and rec.get("file") and (root / "assets" / "ph" / f"{slug}.webp").exists():
            seen.setdefault(rec["name"], []).append((slug, rec))
    for name, recs in seen.items():
        if len(recs) == 1:          # two players with the same name: no photo rather than the wrong one
            PHOTOS[name] = recs[0]


def photo_credit(name):
    """'Photo: author, licence, via Wikimedia Commons' with links, or ''."""
    if name not in PHOTOS:
        return ""
    _, r = PHOTOS[name]
    lic = f'<a href="{E(r["licence_url"])}" target="_blank" rel="noopener license">{E(r["licence"])}</a>' if r.get("licence_url") else E(r["licence"])
    return f'Photo: <a href="{E(r["src"])}" target="_blank" rel="noopener">{E(r["author"])}</a>, {lic}, via Wikimedia Commons'


def avatar(name, team, size="md", num=""):
    """Free-licensed photo when one passed review; otherwise jersey number in team colour (initials if no number)."""
    if name in PHOTOS:
        slug, r = PHOTOS[name]
        px = {"sm": 34, "md": 44, "lg": 84, "xl": 116}.get(size, 44)
        return (f'<img class="av av-{size} ph" style="--tc:{color(team)}" src="/assets/ph/{slug}.webp?v={E(r.get("checked", ""))}" '
                f'alt="{E(name)}" width="{px}" height="{px}" loading="lazy" decoding="async">')
    num = str(num or "").strip()
    if num and len(num) <= 3:
        return f'<span class="av av-{size} jn" style="--tc:{color(team)}" title="#{E(num)}">{E(num)}</span>'
    return f'<span class="av av-{size}" style="--tc:{color(team)}">{E(initials(name))}</span>'


def badge(team, size="", c=None):
    return f'<span class="tb {size}" style="--tc:{c or color(team)}">{E(team)}</span>'


def rate_cls(h, n):
    p = 100 * h / n if n else 0
    return "hi" if p >= 80 else "mid" if p >= 60 else "lo"


def rate(hn):
    h, n = hn
    return f'<span class="rate {rate_cls(h, n)}">{h}/{n}</span>'


def streak(n):
    return f'<span class="stk">{n}</span>' if n >= 3 else f'<span class="muted">{n or "–"}</span>'


def boxes(values, line, yesno=False):
    return '<span class="boxes">' + "".join(
        f'<i class="{"y" if v >= line else "n"}">{("✓" if v >= line else "✗") if yesno else v}</i>' for v in values) + "</span>"


def bio_html(bio):
    """Height, weight, country, college, draft as small facts; skips anything missing."""
    bio = bio or {}
    facts = []
    if bio.get("age"):
        try:
            born = date.fromisoformat(bio["born"]).strftime("%-d %b %Y")
            facts.append(("Age", f"{bio['age']} · born {born}"))
        except (ValueError, KeyError, TypeError):
            facts.append(("Age", str(bio["age"])))
    h = str(bio.get("height") or "")
    if "-" in h:
        try:
            ft, inch = (int(x) for x in h.split("-")[:2])
            facts.append(("Height", f"{ft}'{inch}\" · {round((ft * 12 + inch) * 2.54)} cm"))
        except ValueError:
            pass
    w = str(bio.get("weight") or "")
    if w.isdigit():
        facts.append(("Weight", f"{w} lb · {round(int(w) * 0.4536)} kg"))
    if bio.get("country"):
        facts.append(("Country", str(bio["country"])))
    if bio.get("college"):
        facts.append(("College / Club", str(bio["college"])))
    if bio.get("draft_year"):
        d = str(bio["draft_year"])
        if bio.get("draft_round") and bio.get("draft_number"):
            d += f" · Round {bio['draft_round']}, pick {bio['draft_number']}"
        facts.append(("Draft", d))
    elif any(bio.get(k) for k in ("height", "weight", "country")):
        facts.append(("Draft", "Undrafted"))
    if not facts:
        return ""
    return '<dl class="bio">' + "".join(f"<div><dt>{E(k)}</dt><dd>{E(v)}</dd></div>" for k, v in facts) + "</dl>"


def et_text(t, fmt="short"):
    """'2026-12-24T03:00:00.000Z' -> 'Wed, Dec 23, 10:00 PM ET' (shown until the page script swaps in local time)."""
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        d = datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York"))
        return d.strftime("%-I:%M %p ET") if fmt == "time" else d.strftime("%a, %b %-d, %-I:%M %p ET")
    except (ValueError, TypeError):
        return str(t or "")


def et_date(t):
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date()
    except (ValueError, TypeError):
        return None


def short_day(ret):
    """'2026-12-26' -> 'Dec 26'; anything else unchanged."""
    try:
        return date.fromisoformat(str(ret)[:10]).strftime("%b %-d") if re.match(r"^\d{4}-\d{2}-\d{2}", str(ret)) else str(ret)
    except ValueError:
        return str(ret)


def tip(t, fmt="short"):
    return f'<time datetime="{E(t)}" data-t="{E(t)}" data-fmt="{fmt}">{E(et_text(t, fmt))}</time>'


def safe_json(obj):
    return json.dumps(obj, separators=(",", ":")).replace("</", "<\\/")


def nice_date(iso):
    try:
        return date.fromisoformat(iso).strftime("%A %-d %B")
    except (ValueError, TypeError):
        return iso or ""


def ticker(model, depth):
    root = "../" * depth
    chips = ""
    for g in model["games"]:
        ca, ch = pair_colors(g["away"], g["home"])
        chips += f"""<a class="tk" href="{root}games/{g['slug']}/" data-live="{E(g['away'])}-{E(g['home'])}" data-day="{E(model['slate_date'] or '')}">
        <span class="tk-t">{tip(g['time'], 'time')}</span>
        <span class="tk-r" data-side="away">{badge(g['away'], c=ca)}<em>{E(g.get('away_rec', ''))}</em></span>
        <span class="tk-r" data-side="home">{badge(g['home'], c=ch)}<em>{E(g.get('home_rec', ''))}</em></span></a>"""
    prev = ""
    try:
        prev = (date.fromisoformat(model["slate_date"]) - timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        pass
    finals = ""
    for x in [x for x in model["results"] if x["date"] == prev]:
        aw = x["away_pts"] > x["home_pts"]
        ca, ch = pair_colors(x["away"], x["home"])
        finals += f"""<a class="tk done" href="{root}games/{x['slug']}/"><span class="tk-t">Final</span>
          <span class="tk-r {'w' if aw else ''}">{badge(x['away'], c=ca)}<b>{x['away_pts']}</b></span>
          <span class="tk-r {'' if aw else 'w'}">{badge(x['home'], c=ch)}<b>{x['home_pts']}</b></span></a>"""
    if finals:
        finals = '<span class="tk-sep">Last night</span>' + finals
    return f"""<div class="ticker"><div class="wrap tk-in"><div class="tk-track"><span class="tk-sep first tn">Tonight</span>{chips or '<span class="muted small tk-none">No games tonight</span>'}{finals}</div></div></div>"""


def page(title, body, description, model, depth=0, active="", root=None, canonical=None, head_extra="", og_image=None):
    root = root if root is not None else "../" * depth
    nav = "".join(
        f'<a href="{root}{href}" class="{"on" if key == active else ""}">{label}</a>'
        for key, href, label in (("today", "", "Tonight"), ("games", "games/", "Games"), ("trends", "trends/", "Trends"), ("teams", "teams/", "Teams"), ("compare", "compare/", "Compare"), ("calls", "top-calls/", "Top calls"), ("community", "community/", "Community")))
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{E(title)}</title>
<meta name="description" content="{E(description)}">
{f'<link rel="canonical" href="https://www.swishline.app/{canonical}"><meta property="og:url" content="https://www.swishline.app/{canonical}">' if canonical is not None else ''}{head_extra}
<script>try{{var t=localStorage.getItem("sl-theme");if(t)document.documentElement.dataset.theme=t;}}catch(e){{}}</script>
<link rel="preload" href="{root}assets/fonts/dm-sans-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="{root}assets/fonts/yeseva-one-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{root}assets/style.css">
<link rel="icon" href="{root}favicon.ico" sizes="48x48">
<link rel="icon" type="image/png" sizes="32x32" href="{root}assets/brand/favicon-32.png">
<link rel="icon" type="image/png" sizes="192x192" href="{root}assets/brand/favicon-192.png">
<link rel="apple-touch-icon" href="{root}assets/brand/apple-touch-icon.png">
<link rel="manifest" href="{root}assets/brand/site.webmanifest">
<meta name="theme-color" content="#6D3BFF">
<meta property="og:site_name" content="swishline">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(description)}">
<meta property="og:image" content="{E(og_image or "https://www.swishline.app/assets/brand/og-image.png")}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:site" content="@swishlineapp">
</head>
<body data-root="{root}"{(' data-sb="' + E(accounts_cfg()["supabase_url"]) + '|' + E(accounts_cfg()["supabase_anon_key"]) + '"') if accounts_cfg().get("enabled") else ''}>
<header class="mast">
  <div class="wrap mast-in">
    <a class="logo" href="{root}" aria-label="swishline home">{logo(root)}</a>
    <nav class="nav">{nav}</nav>
    <div class="search">
      <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2.2"/><path d="m20 20-3.5-3.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
      <input id="q" type="search" placeholder="Search players" autocomplete="off">
      <div class="results" id="results"></div>
    </div>
    <a class="bmc" href="https://buymeacoffee.com/swishlineapp" target="_blank" rel="noopener" aria-label="Buy me a coffee" title="swishline is free. Buy me a coffee to help keep it that way"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 8h12v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5V8z" fill="currentColor"/><path d="M16 9.5h1.5a2.5 2.5 0 0 1 0 5H16" fill="none" stroke="currentColor" stroke-width="2"/><path d="M8 3.5c0 1 1 1.2 1 2.2M11.5 3.5c0 1 1 1.2 1 2.2" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M3 20.5h14" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg><span>Buy me a coffee</span></a>
    {f'<a class="acct" id="acct" href="{root}account/" aria-label="Sign in"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8.5" r="4" fill="currentColor"/><path d="M4 20.5c1.2-4 4.4-6 8-6s6.8 2 8 6" fill="currentColor"/></svg><span>Sign in</span></a>' if accounts_cfg().get("enabled") else ''}
    <button class="theme" id="theme" aria-label="Switch light or dark mode">
      <svg class="i-moon" viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" fill="currentColor"/></svg>
      <svg class="i-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4.5" fill="currentColor"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
    </button>
  </div>
  <nav class="mnav wrap">{nav}</nav>
</header>
{ticker(model, depth)}
<main class="wrap">
{body}
</main>
<footer class="foot">
  <div class="wrap foot-in">
    <a class="logo" href="{root}" aria-label="swishline home">{logo(root, True)}</a>
    <p>NBA player stats and hit rates. Data: balldontlie, birth dates from Wikidata. Stats and research only, not betting advice. swishline does not take bets. Past results don't predict future ones. <span class="age">21+</span></p>
    <div class="foot-links">
      <a href="{root}about/">About</a>
      <a href="{root}accuracy/">Accuracy</a>
      <a href="{root}privacy/">Privacy</a>
      <a href="{root}responsible-gambling/">Play responsibly</a>
      <a href="{root}photo-credits/">Photo credits</a>
      <a href="https://x.com/swishlineapp" target="_blank" rel="noopener">X</a>
      <a href="https://www.tiktok.com/@swishlineapp" target="_blank" rel="noopener">TikTok</a>
      <a href="https://www.instagram.com/swishlineapp" target="_blank" rel="noopener">Instagram</a>
    </div>
    <p class="foot-coffee">swishline is free. <a href="https://buymeacoffee.com/swishlineapp" target="_blank" rel="noopener">☕ Help keep it that way</a></p>
  </div>
</footer>
<script src="{root}assets/app.js"></script>
{f'<script src="{root}assets/members.js" defer></script>' if accounts_cfg().get("enabled") else ''}
<script>window.va = window.va || function () {{ (window.vaq = window.vaq || []).push(arguments); }};</script>
<script defer src="/_vercel/insights/script.js"></script>
</body>
</html>
"""


def sec(title, right=""):
    return f'<div class="sec-h"><h2>{title}</h2>{right}</div>'


# --------------------------------------------------------------- components
def team_label(name):
    """Full team name; the city part is hidden on phones so only the nickname shows (e.g. 76ers)."""
    nick = "Trail Blazers" if name.endswith("Trail Blazers") else name.rsplit(" ", 1)[-1]
    city = name[: len(name) - len(nick)].strip()
    return (f'<span class="tcity">{E(city)} </span>' if city else "") + E(nick)


def est_cell(p):
    if p is None:
        return '<span class="muted">–</span>'
    cls = "hi" if p >= 70 else "mid" if p >= 55 else "lo"
    return f'<span class="estp {cls}" title="swishline estimate: {p}% chance tonight">{p}%</span>'


def trends_table(trends, links, depth, show_filter=False, limit=None):
    root = "../" * depth
    rows = trends[:limit] if limit else trends
    if not rows:
        return '<div class="box empty">No trends for this selection yet.</div>'
    chips = ""
    if show_filter:
        chips = '<div class="seg" id="tchips"><button class="on" data-k="all">All</button>' + "".join(
            f'<button data-k="{k}">{v}</button>' for k, v in MARKETS.items()) + "</div>"
    body = "".join(f"""
      <tr data-m="{t['market']}" onclick="location.href='{root}players/{links[t['player_id']]}/'">
        <td><div class="pcell">{avatar(t['name'], t['team'], 'sm', t.get('num'))}<div><a href="{root}players/{links[t['player_id']]}/">{E(t['name'])}</a> <span class="injslot" data-pid="{t['player_id']}">{inj_pill(t.get('inj'))}</span><small>{E(t['team'])} {'vs' if t['home'] else '@'} {E(t['opp'])}</small><b class="mark mob">{mark_text(t)}</b></div></div></td>
        <td class="hm"><b class="mark">{mark_text(t)}</b></td>
        <td class="hs">{boxes(t.get('last10', []), t['line'], t['market'] in YESNO)}</td>
        <td class="c">{rate(t['l10'])}</td>
        <td class="c hs">{rate(t['season'])}</td>
        <td class="c hm">{streak(t['streak'])}</td>
        <td class="c">{est_cell(t.get('est'))}</td>
      </tr>""" for t in rows)
    return f"""{chips}<div class="box flush tw"><table class="tbl">
      <thead><tr><th>Player</th><th class="hm">Mark</th><th class="hs">Last 10 games</th><th class="c">L10</th><th class="c hs">Season</th><th class="c hm">Streak</th><th class="c" title="swishline estimate: chance he reaches this mark tonight">Est.</th></tr></thead>
      <tbody class="ttb">{body}</tbody></table></div>"""


def form_html(model, team):
    out = ""
    for x in [x for x in model["results"] if team in (x["home"], x["away"])][:5][::-1]:
        mine, theirs = (x["home_pts"], x["away_pts"]) if x["home"] == team else (x["away_pts"], x["home_pts"])
        out += f'<i class="{"w" if mine > theirs else "l"}">{"W" if mine > theirs else "L"}</i>'
    return f'<span class="form">{out}</span>' if out else ""


# -------------------------------------------------------------------- pages
def home_page(model, sm=None):
    trends, links = model["trends"], model["links"]
    by_streak = sorted(trends, key=lambda t: t["streak"], reverse=True)
    lead = by_streak[0] if by_streak else None
    more = [t for t in by_streak[1:6] if t["streak"] >= 3]

    if lead:
        g = model["next_game"].get(next((p["team_id"] for p in model["players"].values() if p["id"] == lead["player_id"]), None))
        game_link = f'<a href="games/{g["slug"]}/">{badge(lead["team"])} {"vs" if lead["home"] else "@"} {badge(lead["opp"])} {tip(g["time"])}</a>' if g else ""
        lead_html = f"""
<article class="lead">
  <div class="lead-main">
    <div class="eyebrow">Longest active streak tonight</div>
    <div class="lead-p">{avatar(lead['name'], lead['team'], 'lg', lead.get('num'))}
      <div><h2 class="lead-name"><a href="players/{links[lead['player_id']]}/">{E(lead['name'])}</a></h2>
      <p class="lead-sub">{mark_text(lead)} in every one of his last <b>{lead['streak']}</b> games</p></div>
    </div>
    <div class="lead-boxes"><span class="muted small">Last 10 games</span>{boxes(lead.get('last10', []), lead['line'], lead['market'] in YESNO)}</div>
    <div class="lead-foot">{game_link}<a class="more" href="players/{links[lead['player_id']]}/">Full profile →</a></div>
  </div>
  <div class="lead-num"><b>{lead['streak']}</b><span>in a row</span></div>
</article>"""
    else:
        lead_html = '<article class="lead"><div class="lead-main"><h2 class="lead-name">Tonight\'s trends appear after the daily update.</h2></div></article>'

    rail = "".join(f"""
      <a class="rrow" href="players/{links[t['player_id']]}/">{avatar(t['name'], t['team'], 'sm', t.get('num'))}
        <div><b>{E(t['name'])}</b><small>{mark_text(t)}</small></div>
        <span class="stk big">{t['streak']}</span></a>""" for t in more) or '<div class="empty">No other long streaks.</div>'

    body = f"""
<section class="sitehead"><h1>Free NBA stats lookup</h1>
  <p>Every player's game log, last 10 games, hit rates and streaks, updated after every game. Free, no sign-up needed.</p>
  <div class="bigsearch"><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2.2"/><path d="m20 20-3.5-3.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
    <input id="q2" type="search" placeholder="Search any player, e.g. Cooper Flagg" autocomplete="off" aria-label="Search any NBA player">
    <div class="results" id="results2"></div></div></section>
<section class="hello" id="hello" hidden>
  <div class="hello-t"><b>New here?</b> Search any player, set a line and see how often he clears it. Join free to save lines to your board, and we mark them ✓ or ✗ after every game.</div>
  <div class="hello-acts"><button class="pbtn" type="button" id="hello-search">🔍 Search a player</button><a class="pbtn pri" href="account/">Join free</a></div>
  <button class="hello-x" type="button" id="hello-x" aria-label="Close">×</button>
</section>
<section class="board" id="board" hidden></section>
<section class="myp" id="myp" hidden></section>
<section class="top-grid">
  {lead_html}
  <aside class="box rail">{sec('More streaks', '<a class="link" href="trends/">All</a>')}{rail}</aside>
</section>
{home_calls(model, sm)}
<section>
  {sec('Top trends tonight', '<a class="link" href="trends/">See all trends</a>')}
  <p class="intro muted">Players who cleared the same mark in at least 8 of their last 10 games.</p>
  {trends_table(trends, links, 0, limit=10)}
</section>
<section>
  {sec('Near the line', '<a class="link" href="trends/#near">See all</a>')}
  <p class="intro muted">Realistic lines at each player's typical output (recent median), and who has been clearing them.</p>
  {trends_table(model.get('near', []), links, 0, limit=5)}
  <p class="note">Updated {tip(model['updated'], 'full')}. Lines are our estimate of a typical line, not bookmaker prices.</p>
</section>
"""
    html_out = page("Free NBA Stats Lookup: Player Game Logs, Hit Rates & Streaks · swishline", body,
                    "Free NBA stats lookup for every player: game logs, last 10 games, hit rates, streaks and tonight's matchups. Updated after every game, no sign-up needed.", model, 0, "today", canonical="")
    # Tells Google the site's name (lowercase) and its logo, for search results.
    site = json.dumps([
        {"@context": "https://schema.org", "@type": "WebSite", "name": "swishline",
         "description": "Free NBA stats lookup: every player's game logs, last 10 games, hit rates and streaks. No sign-up, no paywall.",
         "image": "https://www.swishline.app/assets/brand/og-image.png",
         "alternateName": ["swishline.app"], "url": "https://www.swishline.app/"},
        {"@context": "https://schema.org", "@type": "Organization", "name": "swishline",
         "url": "https://www.swishline.app/", "logo": "https://www.swishline.app/assets/brand/favicon-512.png",
         "sameAs": ["https://www.tiktok.com/@swishlineapp", "https://www.instagram.com/swishlineapp",
                    "https://x.com/swishlineapp"]}])
    return html_out.replace("</head>", f'<script type="application/ld+json">{site}</script>\n</head>', 1)


def trends_page(model):
    body = f"""
<section class="pagehead"><div class="eyebrow">{E(nice_date(model['slate_date']))}</div><h1>Tonight's trends</h1>
<p class="muted">Two ways to look at tonight's slate. Players listed as out on the injury report are left out.</p></section>
<div class="tabs2" id="ttabs"><button class="on" data-t="streak">Streaks</button><button data-t="near">Near the line</button></div>
<div class="seg" id="tchips"><button class="on" data-k="all">All</button>{''.join(f'<button data-k="{k}">{v}</button>' for k, v in MARKETS.items())}</div>
<div class="tpane" data-t="streak">
  <p class="intro muted">Players who cleared the same mark in at least 8 of their last 10 games.</p>
  {trends_table(model['trends'], model['links'], 1)}
</div>
<div class="tpane" data-t="near" hidden>
  <p class="intro muted">A realistic line for each player, set at his recent median (last 15 games) rounded to .5 above it, and how often he cleared it.</p>
  {trends_table(model.get('near', []), model['links'], 1)}
</div>
<p class="note">Updated {tip(model['updated'], 'full')}. Marks are stat thresholds and our own line estimates, not bookmaker prices.</p>
"""
    return page("Tonight's NBA trends · swishline", body,
                "NBA players on tonight's slate with the most consistent hit rates.", model, 1, "trends")


def player_page(pl, model):
    log, team = pl["log"], pl["team"]
    nxt = model["next_game"].get(pl["team_id"])
    n = len(log)
    gp = n

    def avg(key):
        vals = [e["pts"] + e["reb"] + e["ast"] for e in log] if key == "pra" else [e[key] for e in log]
        return round(sum(vals) / len(vals), 1) if vals else 0

    tiles = "".join(f'<div class="tile"><span>{lbl}</span><b>{val}</b></div>' for lbl, val in (
        ("PTS", avg("pts")), ("REB", avg("reb")), ("AST", avg("ast")), ("3PM", avg("fg3m")),
        ("PRA", avg("pra")), ("MIN", avg("min")), ("GP", n)))
    next_html = ""
    if nxt:
        next_html = f'<a class="next" href="../../games/{nxt["slug"]}/">Next: {"vs" if nxt["home"] else "@"} {badge(nxt["opp"])} {tip(nxt["time"])} →</a>'
    if "_gslug" not in model:
        model["_gslug"] = {x["gid"]: x["slug"] for x in model["results"] if "gid" in x}
    gslug = model["_gslug"]

    def grow(e):
        sl = gslug.get(e["gid"])
        return f"""<tr class="glink" onclick="location.href='../../games/{sl}/'">""" if sl else "<tr>"

    def gdate(e):
        sl, d = gslug.get(e["gid"]), E(e['d'][5:].replace('-', '/'))
        return f'<a href="../../games/{sl}/">{d}</a>' if sl else d
    rows = "".join(f"""{grow(e)}<td>{gdate(e)}</td><td>{'vs' if e['home'] else '@'} {badge(e['opp'])}</td>
        <td class="c">{e['min']}</td><td class="c"><b>{e['pts']}</b></td><td class="c">{e['reb']}</td>
        <td class="c">{e['ast']}</td><td class="c">{e['fg3m']}</td><td class="c">{e['pts'] + e['reb'] + e['ast']}</td></tr>""" for e in log)
    if n:
        _l10 = log[:10]
        _l10p = round(sum(e["pts"] for e in _l10) / len(_l10), 1)
        psum_html = (f'<p class="psum">{E(pl["name"])} is averaging <b>{avg("pts")}</b> points, <b>{avg("reb")}</b> rebounds and '
                     f'<b>{avg("ast")}</b> assists in {n} game{"s" if n != 1 else ""} this season'
                     f'{f", and <b>{_l10p}</b> points over his last {len(_l10)}" if n >= 10 else ""}.'
                     + (f' His next game is {"at home against" if nxt["home"] else "away at"} the {E(model["team_names"].get(nxt["opp"], nxt["opp"]))} on {et_date(nxt["time"]).strftime("%A %-d %B")}.'
                        if nxt and et_date(nxt.get("time")) else "") + '</p>')
    else:
        psum_html = ""
    links = model["links"]
    ww = pl.get("ww") or []
    def diff(a, b):
        d = round(a - b, 1)
        cls = "up" if d >= 1 else "down" if d <= -1 else "flat"
        return f'<span class="d {cls}">{"+" if d > 0 else ""}{d}</span>'
    ww_rows = "".join(f"""<tr onclick="location.href='../{links[r['id']]}/'">
        <td><div class="pcell">{avatar(r['name'], r['team'], 'sm', r.get('num'))}<div><a href="../{links[r['id']]}/">{E(r['name'])}</a><small>{r['n_with']} with · {r['n_without']} without</small></div></div></td>
        <td class="c"><span class="wv">{r['min_w']} → </span><b>{r['min_wo']}</b></td>
        <td class="c"><span class="wv">{r['pts_w']} → </span><b>{r['pts_wo']}</b> {diff(r['pts_wo'], r['pts_w'])}</td>
        <td class="c hs"><span class="wv">{r['reb_w']} → </span><b>{r['reb_wo']}</b> {diff(r['reb_wo'], r['reb_w'])}</td>
        <td class="c hs"><span class="wv">{r['ast_w']} → </span><b>{r['ast_wo']}</b> {diff(r['ast_wo'], r['ast_w'])}</td>
        <td class="c"><span class="wv">{r['pra_w']} → </span><b>{r['pra_wo']}</b> {diff(r['pra_wo'], r['pra_w'])}</td></tr>""" for r in ww)
    ww_html = f"""<section>
  {sec('With / without')}
  <p class="intro muted">{E(pl['name'].split(' ')[-1])}'s averages when a key teammate played → when he didn't. Small samples, so treat with care.</p>
  <div class="box flush tw"><table class="tbl num ww">
    <thead><tr><th>When this teammate sat</th><th class="c">MIN</th><th class="c">PTS</th><th class="c hs">REB</th><th class="c hs">AST</th><th class="c">PRA</th></tr></thead>
    <tbody>{ww_rows}</tbody></table></div>
</section>""" if ww else ""
    _ei = est_inputs(pl, model)
    _nx = model["next_game"].get(pl["team_id"])
    _played = [e for e in log if e["min"] > 0]
    data = {"use": [usage_of(_played, model), usage_of(_played[:5], model)],
            "est": _ei, "cal": [EST["cal_a"], EST["cal_b"]], "wo": without_splits(pl, model), "mu": matchup_info(pl, model),
            "vs": (("vs " if _nx["home"] else "@ ") + _nx["opp"]) if _nx else "", "gd": _nx["slug"][:10] if _nx else "",
            "slug": model["links"][pl["id"]], "name": pl["name"], "log": [[e["d"], e["opp"], 1 if e["home"] else 0, e["min"], e["pts"], e["reb"], e["ast"], e["fg3m"], e.get("stl", 0), e.get("blk", 0), model["_gslug"].get(e["gid"], ""), e.get("tov", 0), won(model, e)] for e in log]}
    def _ord(n):
        return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    _bits = []
    _pc = (data["mu"] or {}).get("pace")
    if _pc:
        val, rk, n, lg, mine = _pc
        speed = f"{_ord(rk)} fastest" if rk <= n / 2 else f"{_ord(n + 1 - rk)} slowest"
        _bits.append(f'<span><b>Pace:</b> {E(data["mu"]["opp"])} plays the {speed} ({val} possessions per 48, league {lg})</span>')
    _u, _u5 = data["use"]
    if _u:
        arrow = "" if _u5 is None else (' <span class="d up">▲</span>' if _u5 - _u >= 2 else ' <span class="d down">▼</span>' if _u - _u5 >= 2 else "")
        _bits.append(f'<span><b>Usage:</b> {_u}% this season' + (f' · {_u5}% last 5{arrow}' if _u5 is not None else "") + '</span>')
    ctx_html = f'<div class="ctx">{"".join(_bits)}</div>' if _bits else ""
    body = f"""
<div class="crumbs"><a href="../../">Tonight</a> / {E(pl['name'])}</div>
<section class="phead" style="--tc:{color(team)}">
  {avatar(pl['name'], team, 'xl', pl.get('num'))}
  <div class="pinfo">
    <div class="eyebrow">{team_a(model, team, '../../')}{(' · ' + E(pl['pos'])) if pl.get('pos') else ''}</div>
    <h1>{E(pl['name'])}</h1>
    {psum_html}
    <div class="injline"{'' if pl.get('inj') else ' hidden'}><span class="injslot" data-pid="{pl['id']}" data-long="1">{inj_pill((pl.get('inj') or {}).get('status'), (pl.get('inj') or {}).get('ret'))}</span> <span class="muted small">on the latest injury report</span></div>
    {next_html}
    <div class="pacts"><a class="pbtn" href="../../compare/?a={model['links'][pl['id']]}">⇄ Compare</a>{f'<button class="pbtn" type="button" id="share">↗ Share</button><button class="pbtn fol" type="button" data-slug="{model["links"][pl["id"]]}">☆ Follow</button>' if accounts_cfg().get("enabled") else ''}</div>
    {'<p class="soc" id="soc-f" hidden></p>' if accounts_cfg().get("enabled") else ''}
    {f'<p class="phcred">{photo_credit(pl["name"])}</p>' if pl["name"] in PHOTOS else ''}
  </div>
</section>
<div class="tiles">{tiles}</div>
{bio_html(pl.get('bio'))}

<section>
  {sec('Hit rates')}
  <div class="box">
    <div class="controls">
      <div class="seg" id="pchips"></div>
      <div class="linebox"><button id="side" class="side" type="button" aria-label="Switch over or under" title="Tap to switch Over / Under">Over</button><button id="minus" aria-label="Lower">−</button><input id="line" type="number" step="0.5" min="0"><button id="plus" aria-label="Raise">+</button></div>
      <div class="filt" id="filt"></div>{'<button class="pbtn sv" type="button" id="saveln" hidden>☆ Save line</button><p class="soc" id="soc-l" hidden></p>' if accounts_cfg().get("enabled") else ''}
    </div>
    <div class="est" id="est" hidden></div>
    <div class="mup" id="mup" hidden></div>
    <div class="h2h" id="h2h" hidden></div>
    {ctx_html}
    <div class="rates" id="rates"></div>
    <div class="wo" id="wo" hidden></div>
    <div class="chart" id="chart"></div>
    <p class="note" id="cnote">Oldest game on the left. Green = cleared the line. Tap a bar for the box score.</p>
  </div>
  <div class="box flush tw" style="margin-top:14px"><table class="tbl num mx">
    <thead><tr><th>Market</th><th class="c">Line</th><th class="c">L5</th><th class="c">L10</th><th class="c">L20</th><th class="c">Season</th></tr></thead>
    <tbody id="matrix"></tbody></table></div>
</section>

{ww_html}

<section>
  {sec('Game log')}
  <div class="box flush tw"><table class="tbl num glog">
    <thead><tr><th>Date</th><th>Opponent</th><th class="c">MIN</th><th class="c">PTS</th><th class="c">REB</th><th class="c">AST</th><th class="c">3PM</th><th class="c">PRA</th></tr></thead>
    <tbody>{rows}</tbody></table></div>
</section>
<script id="pdata" type="application/json">{safe_json(data)}</script>
"""
    slug = model["links"][pl["id"]]
    l10 = log[:10]
    l10p = round(sum(e["pts"] for e in l10) / len(l10), 1) if l10 else 0
    nxt_txt = (f" Next game: {'vs' if nxt['home'] else '@'} {nxt['opp']}." if nxt else "")
    desc = (f"{pl['name']} ({team}) stats this season: {avg('pts')} PTS, {avg('reb')} REB, {avg('ast')} AST in {gp} game{'s' if gp != 1 else ''}"
            f"{f', {l10p} PTS over his last {len(l10)}' if gp >= 10 else ''}.{nxt_txt} Full game log, last 10 games and hit rates.") if gp else \
           f"{pl['name']} ({team}) stats, game log and hit rates."
    ld = safe_json({"@context": "https://schema.org", "@type": "ProfilePage",
                    "url": f"https://www.swishline.app/players/{slug}/",
                    "mainEntity": {"@type": "Person", "name": pl["name"],
                                   **({"jobTitle": "Basketball player"}),
                                   **({"affiliation": {"@type": "SportsTeam", "name": (model.get("team_info", {}).get(team) or {}).get("name", team)}} if team else {})}})
    return page(f"{pl['name']} Stats: Game Log, Last 10 Games & Hit Rates · swishline", body, desc, model, 2,
                canonical=f"players/{slug}/", head_extra=f'<script type="application/ld+json">{ld}</script>',
                og_image=f"https://www.swishline.app/api/og?p={slug}&v={model['updated'][:10]}")


# ------------------------------------------------------- hit-chance estimate
# Settings chosen and tested by backtest (scripts/backtest: fitted on games before 20 Nov 2026,
# tested on the 40,792 predictions after it): beats last-10 and season hit rates for every stat.
EST = {"wm": 0.5, "ko": 80, "kd": 80, "c_min": 1.0, "w_ret": 0.6, "gap": 14, "cal_a": 0.90, "cal_b": -0.09,
       "disp": {"pts": 3.6, "reb": 1.6, "ast": 1.3, "fg3m": 1.3, "pra": 3.4,
                # added Dec 24, backtested on December games with earlier games only: each beats the last-10
                # hit rate and the shared calibration fits them (stl .533 vs .552, blk .412 vs .430,
                # tov .566 vs .587, sb .573 vs .597, pr .687 vs .706, pa .680 vs .700, ra .656 vs .682 log loss)
                "stl": 1.3, "blk": 1.2, "tov": 1.3, "sb": 1.3, "pr": 3.5, "pa": 3.5, "ra": 1.6}}
EST_STATS = ("pts", "reb", "ast", "fg3m", "pra", "stl", "blk", "tov", "pr", "pa", "ra", "sb")
EST_PARTS = {"pra": ("pts", "reb", "ast"), "pr": ("pts", "reb"), "pa": ("pts", "ast"), "ra": ("reb", "ast"), "sb": ("stl", "blk")}


def _stat(e, k):
    return sum(e.get(x) or 0 for x in EST_PARTS[k]) if k in EST_PARTS else (e.get(k) or 0)


def nb_tail(mu, var, t):
    """Chance of t or more, for a count with this mean and variance (negative binomial; Poisson if var <= mean)."""
    import math
    if t <= 0:
        return 1.0
    mu = max(mu, 0.05)
    if var <= mu * 1.0001:
        p, cdf = math.exp(-mu), 0.0
        for k in range(int(t)):
            cdf += p
            p *= mu / (k + 1)
        return max(0.0, min(1.0, 1 - cdf))
    r = mu * mu / (var - mu)
    q = r / (r + mu)
    p, cdf = math.exp(r * math.log(q)), 0.0
    for k in range(int(t)):
        cdf += p
        p *= (k + r) / (k + 1) * (1 - q)
    return max(0.0, min(1.0, 1 - cdf))


def calibrate(p):
    import math
    p = min(max(p, 1e-6), 1 - 1e-6)
    z = EST["cal_a"] * math.log(p / (1 - p)) + EST["cal_b"]
    return 1 / (1 + math.exp(-z))


def teammates_out(pl, model):
    """Regular teammates (20+ min, played most games and 3 of the team's last 5) listed as Out tonight.
    Players already out for a while are left out: their absence is already in the recent minutes."""
    if "_tdates" not in model:
        td = {}
        for q in model["players"].values():
            for e in q["log"]:
                if e["min"] > 0 and e.get("team_id", q["team_id"]) == q["team_id"]:
                    td.setdefault(q["team_id"], {}).setdefault(e["d"], set()).add(q["id"])
        model["_tdates"] = td
    games = model["_tdates"].get(pl["team_id"], {})
    last5 = sorted(games)[-5:]
    out = []
    for q in model["players"].values():
        if q["team_id"] != pl["team_id"] or q["id"] == pl["id"]:
            continue
        if not ((q.get("inj") or {}).get("status") or "").lower().startswith("out"):
            continue
        played = [e for e in q["log"] if e["min"] > 0 and e.get("team_id", q["team_id"]) == q["team_id"]]
        if len(played) < 5 or len(played) < 0.6 * len(games):
            continue
        am = sum(e["min"] for e in played) / len(played)
        if am < 20 or sum(1 for d in last5 if q["id"] in games[d]) < 3:
            continue
        out.append((q["name"], am, q["id"]))
    return out


def pace_usage(model):
    """Team pace (possessions per 48 minutes) with ranks (1 = fastest), and each player-game's usage rate.
    Possessions = FGA + 0.44 x FTA - OREB + TOV (the standard estimate). Usage = share of his team's
    possessions he finished with a shot, free throws or a turnover while on the floor."""
    if "_pace" in model:
        return model["_pace"]
    tg = {}   # (gid, team_id) -> totals
    for q in model["players"].values():
        for e in q["log"]:
            if "fga" not in e or e["min"] <= 0:
                continue
            t = tg.setdefault((e["gid"], e.get("team_id", q["team_id"])), {"min": 0, "poss": 0.0, "use": 0.0, "opp": e["opp"], "d": e["d"]})
            t["min"] += e["min"]
            t["poss"] += e["fga"] + 0.44 * e["fta"] - e["oreb"] + e["tov"]
            t["use"] += e["fga"] + 0.44 * e["fta"] + e["tov"]
    abbr = {}
    for q in model["players"].values():
        for e in q["log"]:
            abbr.setdefault(e.get("team_id", q["team_id"]), None)
    games = {}
    for (gid, tid), t in tg.items():
        games.setdefault(gid, []).append((tid, t))
    team_p, game_pace = {}, {}
    for gid, sides in games.items():
        if len(sides) != 2 or min(t["min"] for _, t in sides) < 200:
            continue
        mins = sum(t["min"] for _, t in sides) / 2 / 5            # game length in minutes (48, or more with OT)
        pace = sum(t["poss"] for _, t in sides) / 2 * 48 / mins
        for tid, _ in sides:
            team_p.setdefault(tid, []).append(pace)
        for _, t in sides:   # per-game pace by date and opponent, saved for testing the estimate
            game_pace[f'{t["d"]}|{t["opp"]}'] = round(pace, 1)
    pace = {tid: round(sum(v) / len(v), 1) for tid, v in team_p.items() if len(v) >= 3}
    ranked = sorted(pace, key=lambda t: -pace[t])
    out = {"team": {t: (pace[t], i + 1) for i, t in enumerate(ranked)}, "n": len(ranked), "tg": tg, "games": game_pace,
           "league": round(sum(pace.values()) / len(pace), 1) if pace else None}
    model["_pace"] = out
    return out


def usage_of(entries, model):
    """Usage rate (%) over a set of a player's games, minutes-weighted."""
    tg = pace_usage(model)["tg"]
    num = den = 0.0
    for e in entries:
        t = tg.get((e["gid"], e.get("team_id")))
        if not t or "fga" not in e or e["min"] <= 0 or t["use"] <= 0:
            continue
        num += e["fga"] + 0.44 * e["fta"] + e["tov"]
        den += e["min"] * t["use"] / (t["min"] / 5)
    return round(100 * num / den, 1) if den > 0 else None


def team_id_of(model, abbr_):
    for q in model["players"].values():
        if q.get("team") == abbr_:
            return q["team_id"]
    return None


def without_splits(pl, model):
    """For each regular teammate listed Out tonight: the dates this season he missed and this player played."""
    if not est_inputs(pl, model):
        return []
    games = model["_tdates"].get(pl["team_id"], {})
    mine = {e["d"] for e in pl["log"] if e["min"] > 0}
    out = []
    for name, _, qid in teammates_out(pl, model):
        dates = sorted(d for d in games if qid not in games[d] and d in mine)
        ds = set(dates)
        out.append({"n": name, "d": dates, "u": usage_of([e for e in pl["log"] if e["d"] in ds], model)})
    return out


def matchup_info(pl, model):
    """What tonight's opponent allows to this player's position, per stat, with rank (1 = allows the most)."""
    nxt = model["next_game"].get(pl["team_id"])
    b = pos_bucket(pl.get("pos"))
    d = team_defence(model).get(nxt["opp"], {}) if nxt else {}
    if not b or b not in d or d.get("_n", 0) < 3:
        return None
    n = sum(1 for t in team_defence(model).values() if t.get("_n", 0) >= 3)
    pu = pace_usage(model)
    otid = team_id_of(model, nxt["opp"])
    op, mine = pu["team"].get(otid), pu["team"].get(pl["team_id"])
    return {"opp": nxt["opp"], "pos": POS_NAMES[b].lower(), "n": n,
            "s": {k: [d[b][k], d[b].get(k + "_rank")] for k, _ in DEF_STATS},
            "pace": ([op[0], op[1], pu["n"], pu["league"], mine[0] if mine else None] if op else None)}


def won(model, e):
    """1 if the player's team won that game, 0 if it lost, -1 if the score isn't known."""
    if "_res" not in model:
        model["_res"] = {x["gid"]: (x["home_pts"], x["away_pts"]) for x in model.get("results", []) if x.get("gid") is not None}
    r = model["_res"].get(e.get("gid"))
    if not r or r[0] == r[1]:
        return -1
    return 1 if (r[0] > r[1]) == bool(e["home"]) else 0


def est_inputs(pl, model):
    """Mean and variance of each stat for the player's next game, or None if there's no game or too few games."""
    nxt = model["next_game"].get(pl["team_id"])
    log = [e for e in pl["log"] if e["min"] > 0]
    if not nxt or len(log) < 5:
        return None
    if "_est" not in model:
        model["_est"] = {}
    if pl["id"] in model["_est"]:
        return model["_est"][pl["id"]]
    smin = sum(e["min"] for e in log) / len(log)
    rmin = sum(e["min"] for e in log[:5]) / 5
    wm = EST["wm"]
    # Just back from a long absence (14+ days between games in his last 5): recent minutes come from
    # the games since he returned, weighted more (tested Dec 16: clearly better for returning players).
    from datetime import date as _date
    for i in range(min(5, len(log) - 1)):
        if (_date.fromisoformat(log[i]["d"]) - _date.fromisoformat(log[i + 1]["d"])).days > EST["gap"]:
            post = log[:i + 1]
            rmin = sum(e["min"] for e in post) / len(post)
            wm = EST["w_ret"]
            break
    pmin = wm * rmin + (1 - wm) * smin
    gone = teammates_out(pl, model)
    # Extra minutes when regular teammates are out, in proportion to how far he is from a full workload:
    # bench players pick up most of them, a star already near 36-38 minutes only a little (tested Dec 15).
    missing = sum(g[1] for g in gone)
    pmin = min(42.0, pmin + EST["c_min"] * missing * max(0.0, 44 - pmin) / 48 / 5)
    tot_min = sum(e["min"] for e in log) or 1
    dfn = team_defence(model)
    opp = dfn.get(nxt["opp"], {})
    b = pos_bucket(pl.get("pos"))
    teams = [t for t in dfn.values() if t.get("_n", 0) >= 3 and b in t]
    out = {}
    for k in EST_STATS:
        vals = [_stat(e, k) for e in log]
        mu = sum(vals) / tot_min * pmin
        parts = EST_PARTS.get(k, (k,))
        # opponent adjustment only for stats the defence table tracks (not steals, blocks, turnovers)
        if b and b in opp and teams and all(x in opp[b] for x in parts):
            o = sum(opp[b][x] for x in parts)
            lg = sum(sum(t[b][x] for x in parts) for t in teams) / len(teams)
            n = opp.get("_n", 0)
            if lg > 0 and n >= 3:
                mu *= 1 + n / (n + EST["ko"]) * (o / lg - 1)
        mean = sum(vals) / len(vals)
        if mean < 1.0:
            # he averages under one of these a game (blocks for a guard, threes for a centre): a % for it says
            # little, so no estimate (Arthur, Dec 25)
            continue
        pv = sum((v - mean) ** 2 for v in vals) / len(vals)
        disp = pv / max(mean, 0.1)
        disp = (len(vals) * disp + EST["kd"] * EST["disp"][k]) / (len(vals) + EST["kd"])
        out[k] = [round(mu, 3), round(max(mu * 1.0001, disp * mu), 3)]
    if gone:
        out["out"] = [g[0] for g in gone]
    model["_est"][pl["id"]] = out
    return out


def est_pct(pl, model, k, t):
    """Calibrated chance (0-100) that the player gets t or more of stat k in his next game."""
    inp = est_inputs(pl, model) if k in EST_STATS else None
    if not inp or k not in inp:
        return None
    return round(100 * calibrate(nb_tail(inp[k][0], inp[k][1], t)))


# ------------------------------------------------------- defence by position
POS_NAMES = {"G": "Guards", "F": "Forwards", "C": "Centers"}
DEF_STATS = (("pts", "PTS"), ("reb", "REB"), ("ast", "AST"), ("fg3m", "3PM"))


def pos_bucket(pos):
    """Big men are often listed F-C or C-F, so anyone with a C is a center; G, G-F, SG, PG are guards."""
    pos = (pos or "").upper().strip()
    if not pos:
        return None
    if "C" in pos.split("-"):
        return "C"
    if pos.startswith(("G", "SG", "PG")):
        return "G"
    return "F"


def team_defence(model):
    """What each team allows per game to guards, forwards and centers, with ranks.
    Rank 1 = allows the most (easiest matchup for that position)."""
    if "_defence" in model:
        return model["_defence"]
    sums, games = {}, {}
    for p in model["players"].values():
        bucket = pos_bucket(p.get("pos"))
        if not bucket:
            continue
        for e in p["log"]:
            opp = e["opp"]
            games.setdefault(opp, set()).add(e["gid"])
            t = sums.setdefault(opp, {}).setdefault(bucket, {k: 0 for k, _ in DEF_STATS})
            for k, _ in DEF_STATS:
                t[k] += e.get(k, 0) or 0
    out = {}
    for team, by in sums.items():
        n = len(games.get(team, ())) or 1
        out[team] = {b: {k: round(v / n, 1) for k, v in st.items()} for b, st in by.items()}
        out[team]["_n"] = n
    teams = [t for t in out if out[t]["_n"] >= 3]
    for b in POS_NAMES:
        for k, _ in DEF_STATS:
            ranked = sorted((t for t in teams if b in out[t]), key=lambda t: -out[t][b][k])
            for i, t in enumerate(ranked, 1):
                out[t][b][k + "_rank"] = i
    model["_defence"] = out
    return out


def defence_table(team, model, compact=False):
    d = team_defence(model).get(team)
    if not d or d.get("_n", 0) < 3:
        return '<div class="muted small">Not enough games yet.</div>'
    n_teams = sum(1 for t in team_defence(model).values() if t.get("_n", 0) >= 3)

    def cell(b, k):
        v = d.get(b, {}).get(k)
        r = d.get(b, {}).get(k + "_rank")
        if v is None:
            return '<td class="c muted">–</td>'
        cls = "soft" if r and r <= 10 else "tough" if r and r > n_teams - 10 else "mid"
        return f'<td class="c">{v}<span class="rk {cls}" title="Rank {r} of {n_teams}: 1 = allows the most">{r}</span></td>'
    rows = "".join(f'<tr><td><b>{POS_NAMES[b]}</b></td>{"".join(cell(b, k) for k, _ in DEF_STATS)}</tr>' for b in POS_NAMES)
    return f"""<div class="box flush tw"><table class="tbl num dtab"><thead><tr><th>Allowed to</th>{''.join(f'<th class="c">{l}</th>' for _, l in DEF_STATS)}</tr></thead>
      <tbody>{rows}</tbody></table></div>"""


DEF_NOTE = ('<p class="note">Points, rebounds, assists and threes allowed per game this season, by the opponent\'s listed position. '
            'The small number is the rank out of 30: <span class="rk soft">1</span> allows the most (easiest matchup), '
            '<span class="rk tough">30</span> allows the least.</p>')


def injury_report(g, model):
    links = model["links"]
    cols = []
    for tid, team in ((g["away_id"], g["away"]), (g["home_id"], g["home"])):
        hurt = [p for p in model["players"].values() if p["team_id"] == tid and p.get("inj")]
        hurt.sort(key=lambda p: (0 if (p["inj"].get("status") or "").lower().startswith("out") else 1, -len(p["log"])))
        items = "".join(f"""<a class="irow" href="../../players/{links[p['id']]}/">{avatar(p['name'], team, 'sm', p.get('num'))}
            <b>{E(p['name'])}</b>{inj_pill(p['inj'].get('status'), p['inj'].get('ret'))}</a>""" for p in hurt)
        cols.append(f"""<div class="box ibox"><div class="ihead">{badge(team)} {E(model['team_names'].get(team, team))}</div>
            {items or '<div class="muted small">No players on the injury report.</div>'}</div>""")
    return f"""<section>{sec('Injury report')}<div class="two">{''.join(cols)}</div>
<p class="note">Status from the latest injury report at the time of the update. Check again close to tip-off.</p></section>"""


def game_page(g, model):
    use_game_colors(g["away"], g["home"])
    try:
        return _game_page(g, model)
    finally:
        _COLOR_OVERRIDE.clear()


def _game_page(g, model):
    links = model["links"]
    trends = [t for t in model["trends"] if t["team"] in (g["home"], g["away"])]

    def roster(team_id, team):
        pls = [p for p in model["players"].values() if p["team_id"] == team_id and len(p["log"]) >= 3]

        def l10(p, k):
            sub = p["log"][:10]
            return round(sum(e[k] for e in sub) / len(sub), 1)
        pls.sort(key=lambda p: l10(p, "min"), reverse=True)
        rows = "".join(f"""<tr onclick="location.href='../../players/{links[p['id']]}/'">
            <td><div class="pcell">{avatar(p['name'], team, 'sm', p.get('num'))}<a href="../../players/{links[p['id']]}/">{E(p['name'])}</a></div></td>
            <td class="c">{l10(p, 'min')}</td><td class="c"><b>{l10(p, 'pts')}</b></td><td class="c">{l10(p, 'reb')}</td>
            <td class="c">{l10(p, 'ast')}</td><td class="c hs">{l10(p, 'fg3m')}</td></tr>""" for p in pls[:9])
        return f"""<div>{sec(badge(team) + ' ' + team_a(model, team, '../../'), '<span class="muted small">Last 10 avg</span>')}
          <div class="box flush tw"><table class="tbl num sortable"><thead><tr><th>Player</th><th class="c">MIN</th><th class="c">PTS</th><th class="c">REB</th><th class="c">AST</th><th class="c hs">3PM</th></tr></thead>
          <tbody>{rows or '<tr><td colspan="6" class="muted">No data yet</td></tr>'}</tbody></table></div></div>"""

    h2h = [x for x in model["results"] if {x["home"], x["away"]} == {g["home"], g["away"]}]
    h2h_html = "".join(
        f'<a class="h2h" href="../{x["slug"]}/"><span class="muted">{E(x["date"][5:].replace("-", "/"))}</span><span>{badge(x["away"])} <b>{x["away_pts"]}</b> – <b>{x["home_pts"]}</b> {badge(x["home"])}</span></a>'
        for x in h2h) or '<div class="empty">First meeting this season.</div>'

    body = f"""
<div class="crumbs"><a href="../../">Tonight</a> / {E(g['away'])} @ {E(g['home'])}</div>
<section class="mhead">
  <div class="mteam" style="--tc:{color(g['away'])}">{badge(g['away'], 'xl')}<b>{team_a(model, g['away'], '../../')}</b><span>{E(g.get('away_rec', ''))}</span>{form_html(model, g['away'])}</div>
  <div class="mmid" data-live="{E(g['away'])}-{E(g['home'])}" data-day="{E(model['slate_date'] or '')}"><span class="at">@</span>{tip(g['time'])}</div>
  <div class="mteam" style="--tc:{color(g['home'])}">{badge(g['home'], 'xl')}<b>{team_a(model, g['home'], '../../')}</b><span>{E(g.get('home_rec', ''))}</span>{form_html(model, g['home'])}</div>
</section>
<section>{sec('Trends in this game')}{trends_table(trends, links, 2)}</section>
{injury_report(g, model)}
<section>{sec('How they defend')}
<div class="two">
  <div><div class="dhead">{badge(g['away'])} {E(model['team_names'].get(g['away'], g['away']))} defence <span class="muted small">· faced by {E(g['home'])}</span></div>{defence_table(g['away'], model)}</div>
  <div><div class="dhead">{badge(g['home'])} {E(model['team_names'].get(g['home'], g['home']))} defence <span class="muted small">· faced by {E(g['away'])}</span></div>{defence_table(g['home'], model)}</div>
</div>{DEF_NOTE}</section>
<section class="two">{roster(g['away_id'], g['away'])}{roster(g['home_id'], g['home'])}</section>
<section>{sec('Head to head this season')}<div class="box">{h2h_html}</div></section>
"""
    return page(f"{g['away_name']} vs {g['home_name']} Player Stats & Trends · swishline", body,
                f"{g['away_name']} vs {g['home_name']} player stats: recent form, hit rates, injuries and head-to-head before tip-off.",
                model, 2, canonical=f"games/{g['slug']}/")


# ------------------------------------------------------------------ compare
def compare_page(model):
    chips = "".join(f'<button data-k="{k}"{" class=on" if k == "pts" else ""}>{v}</button>' for k, v in MARKETS.items() if k not in YESNO)
    body = f"""
<section class="pagehead"><div class="eyebrow">Head to head</div><h1>Compare players</h1>
<p class="muted">Pick two players to see their averages, form and hit rates side by side.</p></section>
<div class="cmp-pick">
  <div class="cpick" data-side="a"><input class="cin" type="search" placeholder="First player" autocomplete="off"><div class="results"></div><div class="ccard"></div></div>
  <div class="cvs">vs</div>
  <div class="cpick" data-side="b"><input class="cin" type="search" placeholder="Second player" autocomplete="off"><div class="results"></div><div class="ccard"></div></div>
</div>
<div id="cmp-out" hidden>
  <section>{sec('Averages', '<div class="seg" id="cwin"><button class="on" data-w="0">Season</button><button data-w="10">Last 10</button><button data-w="5">Last 5</button></div>')}
    <div class="box flush tw"><table class="tbl num ctab"><thead><tr><th class="c ca"></th><th class="c">Stat</th><th class="c cb"></th></tr></thead><tbody id="cavg"></tbody></table></div>
  </section>
  <section>{sec('Hit rates')}
    <div class="seg" id="cmk">{chips}</div>
    <div class="linebox">Line <button type="button" id="cminus">−</button><input id="cline" type="number" step="1" inputmode="decimal"><button type="button" id="cplus">+</button><span class="muted small">or more in a game</span></div>
    <div class="box flush tw"><table class="tbl num ctab"><thead><tr><th class="c ca"></th><th class="c">Games</th><th class="c cb"></th></tr></thead><tbody id="crate"></tbody></table></div>
    <div class="two cform"><div><div class="muted small" id="cfa"></div><div class="boxes" id="cba"></div></div><div><div class="muted small" id="cfb"></div><div class="boxes" id="cbb"></div></div></div>
  </section>
</div>
<p class="note">Regular season and NBA Cup games. Updated {tip(model['updated'], 'full')}.</p>
<script src="../assets/compare.js" defer></script>"""
    return page("Compare NBA players · swishline", body, "Compare two NBA players: averages, form and hit rates side by side.", model, 1, "compare")


# --------------------------------------------------------------- games index
def games_index(model):
    info = model.get("team_info", {})

    def nick(t):
        ti = info.get(t) or {}
        name, city = ti.get("name", t), ti.get("city", "")
        return name[len(city):].strip() if city and name.startswith(city) and name != city else name

    def card(away, home, href, top, a_val, h_val, final, a_win=False):
        ca, ch = pair_colors(away, home)
        cls = lambda win: ("w" if win else "l") if final else ""
        live = "" if final else f' data-live="{E(away)}-{E(home)}" data-day="{E(model["slate_date"] or "")}"'
        return f"""<a class="gcard" href="{href}" data-teams="{E(away)} {E(home)}"{live}>
          <span class="gtop">{top}</span>
          <span class="grow {cls(a_win)}" data-side="away">{badge(away, c=ca)}<span class="gn">{E(nick(away))}</span><b>{a_val}</b></span>
          <span class="grow {cls(not a_win)}" data-side="home">{badge(home, c=ch)}<span class="gn">{E(nick(home))}</span><b>{h_val}</b></span></a>"""

    tonight = "".join(card(g["away"], g["home"], f"{g['slug']}/", tip(g["time"], "time"), E(g.get("away_rec", "")), E(g.get("home_rec", "")), False)
                      for g in model["games"])
    by_day = {}
    for x in model["results"]:
        by_day.setdefault(x["date"], []).append(x)
    days = sorted(by_day, reverse=True)
    blocks = ""
    for d in days:
        cards = "".join(card(x["away"], x["home"], f"{x['slug']}/", "Final", x["away_pts"], x["home_pts"], True, x["away_pts"] > x["home_pts"])
                        for x in by_day[d])
        blocks += f"""<section class="gday" id="d{d}">{sec(E(nice_date(d)), f'<span class="muted small">{len(by_day[d])} games</span>')}<div class="ggrid">{cards}</div></section>"""
    opts = "".join(f'<option value="{t}">{E(info[t]["name"])}</option>' for t in sorted(info, key=lambda t: info[t]["name"]))
    dopts = "".join(f'<option value="d{d}">{E(nice_date(d))}</option>' for d in days)
    body = f"""
<section class="pagehead"><div class="eyebrow">{E(str(model['season']))}-{str(model['season'] + 1)[2:]} season</div><h1>Games</h1>
<p class="muted">Every game this season. Click a game for its box score, or tonight's for the preview.</p></section>
<div class="gtools">
  <label class="gsel"><span>Team</span><select id="gteam"><option value="">All teams</option>{opts}</select></label>
  <label class="gsel"><span>Jump to</span><select id="gday"><option value="">Pick a date</option>{dopts}</select></label>
</div>
{f'<section class="gday" id="tonight">{sec("Tonight · " + E(nice_date(model["slate_date"])))}<div class="ggrid">{tonight}</div></section>' if tonight else ''}
{blocks or '<div class="empty">No games played yet.</div>'}
<p class="empty" id="gnone" hidden>No games for this team.</p>
"""
    return page("NBA games, scores & box scores · swishline", body, "Every NBA game this season with final scores and full box scores.", model, 1, "games")


# --------------------------------------------------------------- final games
def final_page(x, model):
    use_game_colors(x["away"], x["home"])
    try:
        return _final_page(x, model)
    finally:
        _COLOR_OVERRIDE.clear()


def _final_page(x, model):
    links = model["links"]
    aw = x["away_pts"] > x["home_pts"]

    def box(team):
        rows = []
        for p in model["players"].values():
            for e in p["log"]:
                if e["gid"] == x["gid"] and (e.get("home") == (team == x["home"])) and e["opp"] == (x["away"] if team == x["home"] else x["home"]):
                    rows.append((p, e))
        rows.sort(key=lambda pe: -pe[1]["min"])
        body = "".join(f"""<tr onclick="location.href='../../players/{links[p['id']]}/'">
            <td><div class="pcell">{avatar(p['name'], team, 'sm', p.get('num'))}<a href="../../players/{links[p['id']]}/">{E(p['name'])}</a></div></td>
            <td class="c">{e['min']}</td><td class="c"><b>{e['pts']}</b></td><td class="c">{e['reb']}</td><td class="c">{e['ast']}</td>
            <td class="c hs">{e['fg3m']}</td><td class="c hs">{e.get('stl', 0)}</td><td class="c hs">{e.get('blk', 0)}</td>
            <td class="c">{e['pts'] + e['reb'] + e['ast']}</td></tr>""" for p, e in rows)
        top = max(rows, key=lambda pe: pe[1]["pts"], default=None)
        return f"""<div>{sec(badge(team) + ' ' + team_a(model, team, '../../'), (f'<span class="muted small">Top scorer: {E(top[0]["name"])}, {top[1]["pts"]}</span>' if top else ''))}
          <div class="box flush tw"><table class="tbl num sortable"><thead><tr><th>Player</th><th class="c">MIN</th><th class="c">PTS</th><th class="c">REB</th><th class="c">AST</th>
          <th class="c hs">3PM</th><th class="c hs">STL</th><th class="c hs">BLK</th><th class="c">PRA</th></tr></thead>
          <tbody>{body or '<tr><td colspan="9" class="muted">No box score available.</td></tr>'}</tbody></table></div></div>"""

    nice = E(nice_date(x["date"]))
    an, hn = model['team_names'].get(x['away'], x['away']), model['team_names'].get(x['home'], x['home'])
    rows_all = [(p, e) for p in model["players"].values() for e in p["log"] if e["gid"] == x["gid"]]
    def leader(team, k):
        r = [pe for pe in rows_all if (pe[1].get("home") == (team == x["home"]))]
        return max(r, key=lambda pe: pe[1][k], default=None)
    win_n, lose_n = (an, hn) if aw else (hn, an)
    hi, lo = max(x["away_pts"], x["home_pts"]), min(x["away_pts"], x["home_pts"])
    bits = []
    for team, tn in ((x["away"], an), (x["home"], hn)):
        t = leader(team, "pts")
        if t:
            bits.append(f'<a href="../../players/{links[t[0]["id"]]}/">{E(t[0]["name"])}</a> led the {E(tn.split(" ")[-1])} with {t[1]["pts"]} points')
    reb, ast = max(rows_all, key=lambda pe: pe[1]["reb"], default=None), max(rows_all, key=lambda pe: pe[1]["ast"], default=None)
    extra = ""
    if reb and ast:
        extra = (f' {E(reb[0]["name"])} had the most rebounds ({reb[1]["reb"]})'
                 + (f' and assists ({ast[1]["ast"]})' if ast[0]["id"] == reb[0]["id"] else f', {E(ast[0]["name"])} the most assists ({ast[1]["ast"]})') + '.')
    summary = (f'<p class="gsum">The {E(win_n)} beat the {E(lose_n)} {hi}–{lo} on {nice}.'
               + (f' {"; ".join(bits)}.' if bits else "") + extra + '</p>') if rows_all else ""
    body = f"""
<div class="crumbs"><a href="../../">Tonight</a> / {E(x['away'])} @ {E(x['home'])}, {nice}</div>
<h1 class="gh1">{E(an)} vs {E(hn)} player stats</h1>
<section class="mhead final">
  <div class="mteam" style="--tc:{color(x['away'])}">{badge(x['away'], 'xl')}<b>{team_a(model, x['away'], '../../')}</b><span class="score {'win' if aw else ''}">{x['away_pts']}</span></div>
  <div class="mmid"><span class="at">Final</span><span>{nice}</span></div>
  <div class="mteam" style="--tc:{color(x['home'])}">{badge(x['home'], 'xl')}<b>{team_a(model, x['home'], '../../')}</b><span class="score {'' if aw else 'win'}">{x['home_pts']}</span></div>
</section>
{summary}
<section class="stack">{box(x['away'])}{box(x['home'])}</section>
"""
    title = f"{an} {x['away_pts']}, {hn} {x['home_pts']}"
    ld = {"@context": "https://schema.org", "@type": "SportsEvent", "name": f"{an} vs {hn}", "sport": "Basketball",
          "startDate": x["date"], "eventStatus": "https://schema.org/EventScheduled",
          "awayTeam": {"@type": "SportsTeam", "name": an}, "homeTeam": {"@type": "SportsTeam", "name": hn},
          "url": f"https://www.swishline.app/games/{x['slug']}/"}
    sd = date.fromisoformat(x["date"]).strftime("%b %-d, %Y")
    return page(f"{an} vs {hn} Match Player Stats & Box Score ({sd}) · swishline", body,
                f"{an} vs {hn} match player stats, {sd}. Final: {title}. Every player's points, rebounds, assists, threes and minutes.",
                model, 2, canonical=f"games/{x['slug']}/",
                head_extra=f'<script type="application/ld+json">{safe_json(ld)}</script>')


# --------------------------------------------------------------------- teams
def team_a(model, team, root):
    ti = model.get("team_info", {}).get(team)
    name = E(model["team_names"].get(team, team))
    return f'<a class="tlink" href="{root}teams/{ti["slug"]}/">{name}</a>' if ti else name


def team_stats(model, team):
    games = [x for x in model["results"] if team in (x["home"], x["away"])]
    out = {"w": 0, "l": 0, "hw": 0, "hl": 0, "aw": 0, "al": 0, "pf": 0, "pa": 0, "games": games}
    for x in games:
        home = x["home"] == team
        mine, theirs = (x["home_pts"], x["away_pts"]) if home else (x["away_pts"], x["home_pts"])
        won = mine > theirs
        out["w" if won else "l"] += 1
        out[("h" if home else "a") + ("w" if won else "l")] += 1
        out["pf"] += mine
        out["pa"] += theirs
    n = len(games) or 1
    out["ppg"], out["opp"] = round(out["pf"] / n, 1), round(out["pa"] / n, 1)
    out["net"] = round(out["ppg"] - out["opp"], 1)
    out["gp"] = len(games)
    out["pct"] = out["w"] / len(games) if games else 0
    l10 = games[:10]
    out["l10"] = sum(1 for x in l10 if (x["home_pts"] > x["away_pts"]) == (x["home"] == team))
    out["l10n"] = len(l10)
    stk, kind = 0, None
    for x in games:
        won = (x["home_pts"] > x["away_pts"]) == (x["home"] == team)
        if kind is None:
            kind = won
        if won != kind:
            break
        stk += 1
    out["streak"] = f"{'W' if kind else 'L'}{stk}" if games else ""
    return out


def teams_page(model):
    info = model.get("team_info", {})
    blocks = []
    for conf in ("East", "West"):
        teams = [t for t in info.values() if t["conf"] == conf]
        rows_data = sorted(((t, team_stats(model, t["abbr"])) for t in teams), key=lambda ts: (-ts[1]["pct"], -ts[1]["w"], -ts[1]["net"]))
        lead = rows_data[0][1] if rows_data else None
        rows = ""
        for i, (t, st) in enumerate(rows_data, 1):
            gb = ((lead["w"] - st["w"]) + (st["l"] - lead["l"])) / 2 if lead else 0
            rows += f"""<tr onclick="location.href='{t['slug']}/'"><td class="c muted">{i}</td>
              <td><div class="pcell">{badge(t['abbr'])}<a href="{t['slug']}/">{team_label(t['name'])}</a></div></td>
              <td class="c"><b>{st['w']}</b></td><td class="c">{st['l']}</td><td class="c hs">{('%.3f' % st['pct']).lstrip('0')}</td>
              <td class="c hs">{'–' if gb == 0 else ('%g' % gb)}</td><td class="c hs">{st['l10']}-{st['l10n'] - st['l10']}</td>
              <td class="c">{E(st['streak'])}</td><td class="c hs {'pos' if st['net'] > 0 else 'neg' if st['net'] < 0 else ''}">{'+' if st['net'] > 0 else ''}{st['net']}</td></tr>"""
        blocks.append(f"""<div>{sec(conf + 'ern Conference')}<div class="box flush tw"><table class="tbl num stand">
          <thead><tr><th class="c">#</th><th>Team</th><th class="c">W</th><th class="c">L</th><th class="c hs">PCT</th><th class="c hs">GB</th><th class="c hs">L10</th><th class="c">STRK</th><th class="c hs">NET</th></tr></thead>
          <tbody>{rows}</tbody></table></div></div>""")
    body = f"""
<section class="pagehead"><div class="eyebrow">{E(str(model['season']))}-{str(model['season'] + 1)[2:]} season</div><h1>Teams</h1>
<p class="muted">Standings by conference. Pick a team for its roster, form, injuries and results. NET is average points scored minus allowed.</p></section>
<section class="stack">{''.join(blocks)}</section>
<p class="note">Updated {tip(model['updated'], 'full')}. Regular season and NBA Cup group games.</p>
"""
    return page("NBA teams & standings · swishline", body, "NBA standings with team pages: rosters, form, injuries and results.", model, 1, "teams")


def team_page(t, model):
    team, links = t["abbr"], model["links"]
    st = team_stats(model, team)
    nxt = model["next_game"].get(t["id"])
    next_html = ""
    if nxt:
        next_html = f'<a class="next" href="../../games/{nxt["slug"]}/">Next: {"vs" if nxt["home"] else "@"} {badge(nxt["opp"])} {tip(nxt["time"])} →</a>'
    tiles = "".join(f'<div class="tile"><span>{lbl}</span><b>{val}</b></div>' for lbl, val in (
        ("RECORD", f"{st['w']}-{st['l']}"), ("HOME", f"{st['hw']}-{st['hl']}"), ("AWAY", f"{st['aw']}-{st['al']}"),
        ("LAST 10", f"{st['l10']}-{st['l10n'] - st['l10']}"), ("PTS", st["ppg"]), ("OPP PTS", st["opp"]),
        ("NET", f"{'+' if st['net'] > 0 else ''}{st['net']}")))

    roster = [p for p in model["players"].values() if p["team"] == team]

    def a(p, k, n=None):
        log = p["log"][:n] if n else p["log"]
        vals = [e["pts"] + e["reb"] + e["ast"] for e in log] if k == "pra" else [e[k] for e in log]
        return round(sum(vals) / len(vals), 1) if vals else 0
    roster.sort(key=lambda p: (-a(p, "min", 10) if len(p["log"]) >= 3 else 0, -len(p["log"])))
    rows = "".join(f"""<tr onclick="location.href='../../players/{links[p['id']]}/'">
        <td><div class="pcell">{avatar(p['name'], team, 'sm', p.get('num'))}<div><a href="../../players/{links[p['id']]}/">{E(p['name'])}</a> {inj_pill((p.get('inj') or {}).get('status'))}<small>{E(p.get('pos') or '')}</small></div></div></td>
        <td class="c">{len(p['log'])}</td><td class="c">{a(p, 'min')}</td><td class="c"><b>{a(p, 'pts')}</b></td>
        <td class="c">{a(p, 'reb')}</td><td class="c">{a(p, 'ast')}</td><td class="c hs">{a(p, 'fg3m')}</td><td class="c hs">{a(p, 'pra')}</td></tr>""" for p in roster)

    res = ""
    for x in st["games"][:12]:
        home = x["home"] == team
        opp = x["away"] if home else x["home"]
        mine, theirs = (x["home_pts"], x["away_pts"]) if home else (x["away_pts"], x["home_pts"])
        won = mine > theirs
        ot = model.get("team_info", {}).get(opp)
        opp_html = f'<a href="../{ot["slug"]}/">{badge(opp)}</a>' if ot else badge(opp)
        res += f"""<div class="res"><span class="muted">{E(x['date'][5:].replace('-', '/'))}</span>
          <span class="ro">{'vs' if home else '@'} {opp_html}</span><span class="wl {'w' if won else 'l'}">{'W' if won else 'L'}</span><b><a class="tlink" href="../../games/{x['slug']}/">{mine}–{theirs}</a></b></div>"""
    res = res or '<div class="empty">No games yet.</div>'

    trends = [x for x in model["trends"] if x["team"] == team]
    near = [x for x in model.get("near", []) if x["team"] == team]
    tr_html = ""
    if trends or near:
        tr_html = f"<section>{sec('Trends tonight')}{trends_table(trends + near, links, 2)}</section>"

    hurt = [p for p in roster if p.get("inj")]
    inj_html = "".join(f"""<a class="irow" href="../../players/{links[p['id']]}/">{avatar(p['name'], team, 'sm', p.get('num'))}
        <b>{E(p['name'])}</b>{inj_pill(p['inj'].get('status'), p['inj'].get('ret'))}</a>""" for p in hurt) \
        or '<div class="muted small">No players on the injury report.</div>'

    body = f"""
<div class="crumbs"><a href="../">Teams</a> / {E(t['name'])}</div>
<section class="phead" style="--tc:{color(team)}">
  {badge(team, 'xl')}
  <div class="pinfo">
    <div class="eyebrow">{E(t['conf'])}ern Conference · {E(t['div'])} division</div>
    <h1>{E(t['name'])}</h1>
    <div class="trow">{form_html(model, team)}<span class="muted small">Last 5</span></div>
    {next_html}
  </div>
</section>
<div class="tiles">{tiles}</div>
{tr_html}
<section>
  {sec('Defence vs position', '<span class="muted small">What opponents score against them</span>')}
  {defence_table(team, model)}{DEF_NOTE}
</section>
<section>
  {sec('Roster', '<span class="muted small">Season averages</span>')}
  <div class="box flush tw"><table class="tbl num">
    <thead><tr><th>Player</th><th class="c">GP</th><th class="c">MIN</th><th class="c">PTS</th><th class="c">REB</th><th class="c">AST</th><th class="c hs">3PM</th><th class="c hs">PRA</th></tr></thead>
    <tbody>{rows or '<tr><td colspan="8" class="muted">No data yet</td></tr>'}</tbody></table></div>
</section>
<section class="two">
  <div>{sec('Injury report')}<div class="box ibox">{inj_html}</div></div>
  <div>{sec('Recent results')}<div class="box">{res}</div></div>
</section>
"""
    return page(f"{t['name']} roster, stats, injuries & results · swishline", body,
                f"{t['name']} record, form, roster averages, injury report and recent results.", model, 2, "teams")


# ------------------------------------------------------------------ account
def popular_players(model, n=8):
    """Top scorers this season (10+ games, not listed Out), for the new-member welcome step."""
    rows = []
    for q in model["players"].values():
        played = [e for e in q["log"] if e["min"] > 0]
        if len(played) < 10 or ((q.get("inj") or {}).get("status") or "").lower().startswith("out") \
                or not model["next_game"].get(q["team_id"]):
            continue
        rows.append((sum(e["pts"] for e in played) / len(played), q))
    rows.sort(key=lambda r: r[0], reverse=True)
    return [{"s": model["links"][q["id"]], "n": q["name"], "t": q["team"]} for _, q in rows[:n] if q["id"] in model["links"]]


def account_page(model, cfg):
    conf = json.dumps({"url": cfg["supabase_url"], "key": cfg["supabase_anon_key"]})
    pop = E(json.dumps(popular_players(model)))
    teams = E(json.dumps({t: color(t) for t in sorted({pl["team"] for pl in model["players"].values() if pl.get("team")})}))
    body = f"""<article class="tpage acc">
  <header class="thead"><div class="eyebrow">Your account</div><h1 id="acc-title">Join swishline</h1>
  <p id="acc-intro">Free, no password. Early members get a special offer if swishline ever launches paid features.</p></header>
  <div class="acc-box" id="acc-out" hidden>
    <ul class="acc-perks">
      <li><b>Your board.</b> Save any line and see it next to tonight's numbers. We mark it ✓ or ✗ after the game and keep your record.</li>
      <li><b>Your players.</b> Follow players and get their next game and recent form on your homepage.</li>
      <li><b>Early-member offer.</b> If swishline ever adds paid features, members from now get a special deal.</li>
    </ul>
    <form id="acc-form" novalidate>
      <label class="acc-lbl" for="acc-handle">Pick a username</label>
      <div class="prof-at"><span>@</span><input class="acc-in" id="acc-handle" maxlength="20" autocapitalize="off" autocomplete="username" spellcheck="false" placeholder="e.g. hooper23" required></div>
      <p class="acc-fine">3 to 20 characters: lowercase letters, numbers and _. It's your public name on swishline, and you can change it later.</p>
      <label class="acc-lbl" for="acc-email">Email</label>
      <input class="acc-in" id="acc-email" type="email" autocomplete="email" placeholder="you@example.com" required>
      <label class="acc-chk"><input type="checkbox" id="acc-age"> <span>I'm of legal age to gamble where I live (21 in Belgium, at least 18 elsewhere).</span></label>
      <p class="acc-fine acc-pubnote">Every member gets a public profile page with this username. Your saved lines, record and followed players show there and on the <a href="../community/">Community</a> page, unless you hide them. Your email is never shown.</p>
      <label class="acc-chk"><input type="checkbox" id="acc-hide"> <span>Hide my saved lines, record and followed players. You can change this any time.</span></label>
      <label class="acc-chk"><input type="checkbox" id="acc-mkt"> <span>Email me when swishline launches paid features, with my early-member offer. Optional, unsubscribe any time.</span></label>
      <button class="acc-btn" type="submit" id="acc-send">Email me a sign-in link</button>
      <div class="acc-or"><span>or</span></div>
      <button class="acc-btn ghost" type="button" id="acc-google">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.3-2.1 3.5-5.2 3.5-8.8z"/><path fill="#34A853" d="M12 24c3.2 0 6-1.1 7.9-2.9l-3.9-3c-1.1.7-2.4 1.2-4 1.2-3.1 0-5.7-2.1-6.6-4.9H1.4v3.1A12 12 0 0 0 12 24z"/><path fill="#FBBC05" d="M5.4 14.4a7.2 7.2 0 0 1 0-4.7V6.6H1.4a12 12 0 0 0 0 10.9l4-3.1z"/><path fill="#EA4335" d="M12 4.8c1.7 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.4 6.6l4 3.1C6.3 6.9 8.9 4.8 12 4.8z"/></svg>
        Continue with Google</button>
      <p class="acc-msg" id="acc-msg" role="status"></p>
      <p class="acc-fine">By joining you agree to how we handle your data in our <a href="../privacy/">privacy policy</a>.</p>
    </form>
  </div>
  <div class="acc-box" id="acc-in" hidden>
    <form class="acc-pick" id="acc-pick" hidden novalidate>
      <h2>Choose your username</h2>
      <p class="acc-fine">Everyone on swishline has one. It's shown on your profile and on the Community page instead of your email.</p>
      <div class="prof-at"><span>@</span><input class="acc-in" id="pick-h" maxlength="20" autocapitalize="off" autocomplete="username" spellcheck="false" placeholder="e.g. hooper23" required></div>
      <p class="acc-fine">3 to 20 characters: lowercase letters, numbers and _.</p>
      <button class="acc-btn" type="submit" id="pick-save">Save username</button>
      <p class="acc-msg" id="pick-msg" role="status"></p>
    </form>
    <section class="prof" id="prof" data-teams="{teams}">
      <div class="prof-top">
        <span class="av av-lg jn prof-av" id="prof-av" style="--tc:#6D3BFF">?</span>
        <div class="prof-id"><b id="prof-name">Your profile</b><span id="prof-handle" class="muted"></span><span id="prof-badge"></span></div>
        <button class="acc-btn ghost prof-edit" type="button" id="prof-edit">Edit profile</button>
      </div>
      <form class="prof-form" id="prof-form" hidden novalidate>
        <label class="acc-lbl" for="prof-dn">Display name</label>
        <input class="acc-in" id="prof-dn" maxlength="30" autocomplete="nickname" placeholder="e.g. Arthur">
        <label class="acc-lbl" for="prof-h">Handle</label>
        <div class="prof-at"><span>@</span><input class="acc-in" id="prof-h" maxlength="20" autocapitalize="off" spellcheck="false" placeholder="e.g. hooper23"></div>
        <p class="acc-fine">3 to 20 characters: lowercase letters, numbers and _.</p>
        <label class="acc-lbl">Profile picture</label>
        <div class="prof-pic"><button class="acc-btn ghost" type="button" id="prof-up">Upload a photo</button><button class="acc-btn ghost" type="button" id="prof-rm" hidden>Remove photo</button>
          <input type="file" id="prof-file" accept="image/jpeg,image/png,image/webp" hidden></div>
        <div class="prof-crop" id="prof-crop" hidden>
          <canvas id="prof-cv" width="440" height="440" aria-label="Drag to move your photo"></canvas>
          <div class="prof-zoom"><span aria-hidden="true">−</span><input type="range" id="prof-z" min="1" max="4" step="0.01" value="1" aria-label="Zoom"><span aria-hidden="true">+</span></div>
          <p class="acc-fine">Drag the photo to move it, use the slider to zoom.</p>
          <div class="prof-acts"><button class="acc-btn" type="button" id="prof-crop-ok">Save photo</button><button class="acc-btn ghost" type="button" id="prof-crop-x">Cancel</button></div>
        </div>
        <p class="acc-fine">Or skip it and use a jersey number. Photos are cropped square and shrunk. Please only use a picture you have the right to share: no other people without their OK, no logos, nothing offensive.</p>
        <div class="prof-row">
          <div><label class="acc-lbl" for="prof-num">Jersey number</label><input class="acc-in" id="prof-num" inputmode="numeric" maxlength="2" placeholder="23"></div>
          <div><label class="acc-lbl" for="prof-team">Colour</label><select class="acc-in" id="prof-team"></select></div>
        </div>
        <div class="prof-acts"><button class="acc-btn" type="submit" id="prof-save">Save profile</button><button class="acc-btn ghost" type="button" id="prof-cancel">Cancel</button></div>
      </form>
      <p class="acc-msg prof-msg" id="prof-msg" role="status"></p>
      <label class="acc-chk prof-pub"><input type="checkbox" id="prof-public"> <span><b>Show my lines publicly.</b> My saved lines, record and followed players appear on my profile page and the <a href="../community/">Community</a> page. My username, name and picture are always on my profile page. My email always stays private.</span></label>
      <a class="prof-link" id="prof-link" href="#" hidden>View my profile →</a>
    </section>
    <div class="acc-card">
      <div class="acc-no">Member <b id="acc-no">#…</b></div>
      <div class="acc-row"><span>Email <small class="muted">(only you see this)</small></span><b id="acc-mail"></b></div>
      <div class="acc-row"><span>Member since</span><b id="acc-since"></b></div>
    </div>
    <label class="acc-chk"><input type="checkbox" id="acc-mkt2"> <span>Email me when swishline launches paid features, with my early-member offer.</span></label>
    <div class="acc-start" id="acc-start" data-pop="{pop}" hidden></div>
    <p class="acc-coffee">Enjoying swishline? <a href="https://buymeacoffee.com/swishlineapp" target="_blank" rel="noopener">Help keep it free ☕</a></p>
    <div class="acc-board" id="acc-board" hidden></div>
    <div class="acc-follows" id="acc-follows" hidden></div>
    <div class="acc-age-ask" id="acc-age-ask" hidden>
      <label class="acc-chk"><input type="checkbox" id="acc-age2"> <span>I'm of legal age to gamble where I live (21 in Belgium, at least 18 elsewhere).</span></label>
    </div>
    <p class="acc-msg" id="acc-msg2" role="status"></p>
    <div class="acc-actions">
      <button class="acc-btn ghost" type="button" id="acc-out-btn">Sign out</button>
      <button class="acc-btn danger" type="button" id="acc-del">Delete my account</button>
    </div>
  </div>
  <noscript><p class="muted">Accounts need JavaScript turned on.</p></noscript>
</article>
<script id="sbcfg" type="application/json">{conf}</script>
<script src="../assets/vendor/supabase.js" defer></script>
<script src="../assets/account.js" defer></script>"""
    return page("Your account · swishline", body, "Join swishline for free.", model, 1, "account")


# -------------------------------------------------------------- static pages
def privacy_html(cfg):
    if not cfg.get("enabled"):
        return PRIVACY
    who = E(cfg.get("controller") or "")
    mail = E(cfg.get("contact") or "swishlineapp@gmail.com")
    extra = f"""
<h2>Who we are</h2>
<p>{f'swishline is run by {who}, who is responsible for your data (the "controller" under the GDPR).' if who else 'swishline is responsible for your account data.'} Contact: <a href="mailto:{mail}">{mail}</a>.</p>
<h2>Accounts</h2>
<p>An account is optional. If you create one, we store your email address, the date you joined, your member number, that you confirmed your age and whether you want emails about paid features. If you use Google sign-in, Google shares your name and email with us. We use this only to run your account and, if you opted in, to email you about paid features and your early-member offer.</p>
<p>Account data is stored with Supabase (our database and sign-in provider) in the EU, and sign-in emails are sent through our email provider. You can turn emails off, or delete your account and all its data, at any time on your account page.</p>
<h2>Profiles and the community</h2>
<p>Every account has a public profile page with a username (like user4821, which you can change), the date you joined, your founding badge if you have one, and the display name and picture you choose to add. Your email is never shown. Members who join from 24 December 2026 also show their saved lines, results and followed players on their profile and the Community page, unless they tick <b>hide</b> when joining or switch it off later on their account page. Members who joined before that keep their lines hidden until they choose to show them. You can hide your lines at any time, and they disappear from the site straight away. Player pages also show how many members follow a player or saved a line, as totals only, without saying who. Pictures you upload are cropped and shrunk on your device, then stored with Supabase. Please only upload pictures you have the right to share.</p>"""
    out = PRIVACY.replace("You can use it without an account, and we don't ask for your name, email address or any other personal details.",
                          "You can use it without an account. Accounts are optional and only store what's listed below.")
    out = out.replace("<h2>What we don't do</h2>\n<p>No accounts, no advertising trackers, no selling or sharing of personal data.</p>",
                      "<h2>What we don't do</h2>\n<p>No advertising trackers, no selling or sharing of personal data, and no emails you didn't ask for.</p>")
    out = out.replace("Because we don't collect personal data, there is usually nothing to retrieve, but you can always contact us at",
                      "You can delete your account yourself on your account page, or contact us at")
    return out.replace("<h2>Changes</h2>", extra.strip() + "\n<h2>Changes</h2>")


# ------------------------------------------------------------ track record
def call_text(c):
    """'30+ points' or '23 or fewer points'."""
    from track import LABEL
    n = int(c["l"] + 0.5) if c["side"] == "o" else int(c["l"] - 0.5)
    return f'{n}+ {LABEL[c["k"]]}' if c["side"] == "o" else f'{n} or fewer {LABEL[c["k"]]}'


def call_link(c):
    return f'players/{c["s"]}/?m={c["k"]}&l={c["l"]}' + ("&s=u" if c["side"] == "u" else "")


def _l10(model, c):
    """How often the call would have come true in his last 10 games."""
    from track import _value
    pl = model["players"].get(c["id"])
    if not pl:
        return ""
    log = [e for e in pl["log"] if e["min"] > 0][:10]
    h = sum(1 for e in log if (_value(e, c["k"]) > c["l"]) == (c["side"] == "o"))
    return f"{h} of {len(log)} last 10"


def _pct(x):
    return f"{round(x)}%"


def tc_row(model, c, pre="../", rank=True, past=False):
    pl = model["players"].get(c["id"]) or {}
    res = {"hit": '<span class="tc-r hit">✓</span>', "miss": '<span class="tc-r miss">✗</span>', "void": '<span class="tc-r void">–</span>'}.get(c["r"], "")
    val = f'<small>{c["v"]} {E(SHORT_LABEL.get(c["k"], ""))}</small>' if c["v"] is not None and not past else ""
    if past:
        got = ("Didn't play" if c["r"] == "void" else f'had {c["v"]} {E(SHORT_LABEL.get(c["k"], ""))}' if c["v"] is not None else "result soon")
        sub = f'{E(c["t"])} {"vs" if c["h"] else "@"} {E(c["o"])} · {got}'
    else:
        sub = f'{E(c["t"])} {"vs" if c["h"] else "@"} {E(c["o"])} · {E(_l10(model, c))}'
    return (f'<a class="tc-row" href="{pre}{call_link(c)}">{f"""<span class="tc-k">{c["top"]}</span>""" if rank and c.get("top") else ""}{avatar(c["n"], c["t"], "sm", pl.get("num"))}'
            f'<span class="tc-main"><b>{E(c["n"])}</b><span>{E(call_text(c))}</span><small>{sub}</small></span>'
            f'<span class="tc-p">{c["c"]}%</span>{res}{val}</a>')


def home_calls(model, sm):
    """Homepage strip: tonight's 3 strongest calls and the running record."""
    if not sm:
        return ""
    today, top = tonight_calls(model, sm)
    if not top:
        return ""
    rec = (f'<span class="muted small">Record: <b>{sm["top_hits"]} of {sm["top_n"]}</b> came true</span>' if sm["top_n"] else '<span class="muted small">Tracked publicly from tonight</span>')
    return (f'<section class="home-calls">{sec("Top calls tonight", f"""<a class="link" href="top-calls/">All 10</a>""")}'
            f'<div class="hc-rec">{rec} · <a href="accuracy/">accuracy</a></div>'
            f'<div class="tc-list">{"".join(tc_row(model, c, pre="") for c in top[:3])}</div></section>')


def tonight_calls(model, sm):
    today = next((d for d in sm["nights"] if d["date"] == model.get("slate_date")), None)
    return today, sorted([c for c in (today or {}).get("calls", []) if c.get("top")], key=lambda c: c["top"])


def top_calls_page(model, sm):
    nights = sm["nights"]
    today, top = tonight_calls(model, sm)
    rows = "".join(tc_row(model, c) for c in top)
    # the 5 strongest calls for each stat (all of them count on the accuracy page)
    from track import STATS, LABEL
    bystat = ""
    if today:
        for k in STATS:
            xs = sorted([c for c in today["calls"] if c["k"] == k], key=lambda c: (-c["c"], c["n"]))[:5]
            if xs:
                bystat += f'<div class="tc-stat"><h3>{E(LABEL[k].capitalize() if k != "pra" else "PTS+REB+AST")}</h3><div class="tc-list">{"".join(tc_row(model, c, rank=False) for c in xs)}</div></div>'

    if not rows:
        rows = ('<p class="muted tc-empty">Tonight\'s top calls appear here once the next slate is set, and stay fixed from the first tip-off.</p>'
                if not today else '<p class="muted tc-empty">No calls were recorded for tonight before the first game started.</p>')
    # past nights
    past = ""
    for d in [d for d in nights if d["date"] != model.get("slate_date")][:7]:
        t = sorted([c for c in d["calls"] if c.get("top")], key=lambda c: c["top"])
        g = [c for c in t if c["r"] in ("hit", "miss")]
        if not t:
            continue
        marks = "".join(f'<span class="tc-dot {c["r"] or "wait"}" title="{E(c["n"])}: {E(call_text(c))}{(" · " + str(c["v"])) if c["v"] is not None else ""}"></span>' for c in t)
        groups = ""
        for r, title in (("hit", "Came true"), ("miss", "Didn't come true"), ("void", "Didn't play"), (None, "Waiting for the result")):
            xs = [c for c in t if c["r"] == r]
            if xs:
                groups += f'<h4 class="tc-gh {r or "wait"}">{title} · {len(xs)}</h4><div class="tc-list">{"".join(tc_row(model, c, rank=False, past=True) for c in xs)}</div>'
        past += (f'<details class="tc-day"><summary class="tc-past"><b>{E(date.fromisoformat(d["date"]).strftime("%a %-d %b"))}</b><span class="tc-dots">{marks}</span>'
                 f'<span class="tc-n">{sum(c["r"] == "hit" for c in g)} of {len(g)}</span><span class="tc-chev" aria-hidden="true"></span></summary>'
                 f'<div class="tc-daybody">{groups}</div></details>')
    rec = (f'<div class="tc-rec"><b>{sm["top_hits"]} of {sm["top_n"]}</b><span>top calls came true{f" ({_pct(100 * sm["top_hits"] / sm["top_n"])})" if sm["top_n"] else ""}'
           f'{f" since {E(nice_date(sm["since"]))}" if sm["since"] else ""}</span></div>') if sm["top_n"] else \
          '<div class="tc-rec"><b>New</b><span>The record starts with the first night\'s results.</span></div>'
    body = f"""
<section class="pagehead"><div class="eyebrow">{E(nice_date(model.get('slate_date')))}</div><h1>Top calls tonight</h1>
<p class="muted">The 5 overs and 5 unders the swishline estimate is most sure about in tonight's games, one per player. They're chosen automatically from the stats, locked when the first game tips off, and graded after the games. No odds and no bookmakers: just what the numbers say.</p></section>
{rec}
<div class="tc-list">{rows}</div>
{f'<section class="tc-bystat">{sec("Strongest calls by stat")}<p class="muted small">The 5 calls the estimate is most sure about for each stat. These aren\'t part of the top-10 record, but every one of them counts on the <a href="../accuracy/">accuracy page</a>.</p><div class="tc-stats">{bystat}</div></section>' if bystat else ''}
{f'<section class="tc-hist">{sec("Earlier nights")}<p class="muted small">Tap a night to see every call and how it ended.</p>{past}</section>' if past else ''}
<p class="muted small tc-foot">How sure the estimate is comes from each player's minutes, recent form, tonight's opponent and who's out. See <a href="../accuracy/">how accurate it has been</a> and <a href="../about/#estimate">how it works</a>. For fun and information only.</p>
"""
    return page("Top Calls Tonight: The NBA Stats Most Likely to Happen · swishline", body,
                "The 5 overs and 5 unders the swishline estimate is most sure about in tonight's NBA games, with a public record of how often they came true.",
                model, 1, active="calls", canonical="top-calls/")


def accuracy_page(model, sm):
    if sm["n"]:
        lead = (f'<div class="acc-big"><div><b>{sm["n"]:,}</b><span>calls graded</span></div>'
                f'<div><b>{_pct(sm["said"])}</b><span>average confidence</span></div>'
                f'<div><b>{_pct(100 * sm["hits"] / sm["n"])}</b><span>came true</span></div></div>')
        brow = "".join(f'<tr><td>{b["label"]}</td><td class="c">{b["n"]:,}</td><td class="c">{_pct(b["said"])}</td><td class="c"><b>{_pct(b["hit"])}</b></td></tr>' for b in sm["buckets"])
        srow = "".join(f'<tr><td>{E(SHORT_LABEL.get(b["k"], b["k"]))}</td><td class="c">{b["n"]:,}</td><td class="c">{_pct(b["said"])}</td><td class="c"><b>{_pct(b["hit"])}</b></td></tr>' for b in sm["by_stat"])
        tables = (f'<section class="acc-t">{sec("By how sure we were")}<div class="tablewrap"><table class="tbl"><thead><tr><th>Estimate</th><th class="c">Calls</th><th class="c">Average</th><th class="c">Came true</th></tr></thead><tbody>{brow}</tbody></table></div>'
                  f'<p class="muted small">If the estimate is honest, the two right columns should be close: when it says about 70%, it should come true about 7 times in 10.</p></section>'
                  f'<section class="acc-t">{sec("By stat")}<div class="tablewrap"><table class="tbl"><thead><tr><th>Stat</th><th class="c">Calls</th><th class="c">Average</th><th class="c">Came true</th></tr></thead><tbody>{srow}</tbody></table></div></section>')
    else:
        lead = '<div class="acc-big"><div><b>Day 1</b><span>The first results come in after tonight\'s games.</span></div></div>'
        tables = ""
    body = f"""
<section class="pagehead"><div class="eyebrow">Updated after every game</div><h1>How accurate is the swishline estimate?</h1>
<p class="muted">Every night, before the first tip-off, we write down the estimate for every rotation player in that night's games: points, rebounds, assists, threes and PTS+REB+AST, each just above or below his last-10 average. After the games we check every one against the box score. Nothing is removed or changed afterwards{f", and the record runs from {E(nice_date(sm['since']))}" if sm["since"] else ""}.</p></section>
{lead}
{tables}
<p class="muted small tc-foot">Players who didn't play are left out. <a href="../top-calls/">See tonight's top calls</a> or <a href="../about/#estimate">how the estimate works</a>.</p>
"""
    return page("swishline Estimate Accuracy: Public Track Record · swishline", body,
                "How often the swishline NBA stat estimate comes true: every call recorded before tip-off and graded after the game, grouped by confidence and by stat.",
                model, 1, active="calls", canonical="accuracy/")


SHORT_LABEL = {"pts": "PTS", "reb": "REB", "ast": "AST", "fg3m": "3PM", "pra": "PRA"}


# --------------------------------------------------------------- community
def _teams_json(model):
    return E(json.dumps({t: color(t) for t in sorted({pl["team"] for pl in model["players"].values() if pl.get("team")})}))


def community_page(model):
    body = f"""
<section class="pagehead"><div class="eyebrow">swishline members</div><h1>Community</h1>
<p class="muted">Lines saved by members who made their profile public. Tap a line to see the player's numbers, or add it to your own board. Results are filled in after every game.</p></section>
<div class="cm" id="cm" data-teams="{_teams_json(model)}">
  <p class="muted cm-load">Loading…</p>
</div>
<p class="muted small tc-foot">Want to show up here? Turn on <b>public profile</b> on <a href="../account/">your account page</a>. Only members who choose it appear, and only with their username.</p>
<script src="../assets/community.js" defer></script>"""
    return page("Community: Lines Saved by swishline Members · swishline", body,
                "See which NBA player lines swishline members saved for tonight's games, their records, and add any line to your own board. Free.",
                model, 1, active="community", canonical="community/")


def profile_page(model):
    body = f"""
<div class="cm" id="up" data-teams="{_teams_json(model)}"><p class="muted cm-load">Loading…</p></div>
<script src="/assets/community.js" defer></script>"""
    html = page("Member profile · swishline", body, "A swishline member's public profile: saved lines, record and favourite players.",
                model, 1, active="community", root="/")
    return html.replace('<meta name="description"', '<meta name="robots" content="noindex">\n<meta name="description"', 1)


def text_page(model, slug, title, description, inner):
    """Same layout for every text page: a centred heading and intro, then one card per section."""
    head, *parts = re.split(r"\s*<h2>", inner.strip())
    cards = ""
    for part in parts:
        h, rest = part.split("</h2>", 1)
        cards += f'<section class="tcard"><h2>{h}</h2>{rest.strip()}</section>'
    body = f"""<article class="tpage">
  <header class="thead">{head.strip()}</header>
  <div class="tgrid" style="--cols:{2 if len(parts) % 2 == 0 and len(parts) % 3 else 3}">{cards}</div>
</article>"""
    return page(f"{title} · swishline", body, description, model, 1)


ABOUT = """
<div class="eyebrow">About</div>
<h1>Clean NBA numbers, no hype.</h1>
<p>swishline shows how often NBA players clear their numbers: hit rates over the last 5, 10 and 20 games and the season, streaks, matchups and injury news for every game on the slate. It updates automatically four times a day, with the last update shortly before most games tip off, and is free to use.</p>
<h2>Where the data comes from</h2>
<p>Box scores, schedules, player details and injury reports come from <a href="https://www.balldontlie.io" target="_blank" rel="noopener">balldontlie</a>. Birth dates come from <a href="https://www.wikidata.org" target="_blank" rel="noopener">Wikidata</a>. "Near the line" lines are our own estimate (a player's recent median), not bookmaker prices.</p>
<h2>How the estimate works</h2>
<p><span id="estimate"></span>The swishline estimate is the chance a player reaches a number in his next game. It combines his production per minute this season, his expected minutes (recent and season, only the games since he came back if he just returned from an absence, plus extra minutes when a regular teammate is listed as out), how much the opponent allows to his position, and how much his numbers usually swing from game to game.</p>
<p>We tested it on every game since 20 November using only information from before each game: when it said 60–70%, it happened 64% of the time, and it beat both last-10 and season hit rates for every stat. A 70% estimate still misses 3 times in 10. It's a statistic, not a tip.</p>
<p>Steals, blocks, turnovers and the two-stat combos (PTS+REB, PTS+AST, REB+AST, STL+BLK) were added in December and tested the same way on December's games: each one beat the last-10 hit rate. For steals, blocks and turnovers the estimate doesn't adjust for the opponent. When a player averages under one of a stat per game (blocks for most guards, threes for most centres), there's no estimate for that stat: a percentage would say very little.</p>
<h2>What swishline is not</h2>
<p>swishline is a stats and research site. We don't take bets, we don't sell picks, and nothing here is betting advice. A hit rate describes the past; it doesn't predict the future. If you bet, only bet what you can afford to lose, and only if you're of legal age: 21 in Belgium, and at least 18 in most other countries.</p>
<h2 id="support">Help swishline stay free</h2>
<p>swishline has no ads and no paywall. The only cost is the live NBA data that updates every player after every game. If it's useful to you, you can buy us a coffee.</p>
<p><a class="coffee-btn" href="https://buymeacoffee.com/swishlineapp" target="_blank" rel="noopener">☕ Buy me a coffee</a></p>
<h2>Contact</h2>
<p>Questions, corrections or ideas: <a href="mailto:swishlineapp@gmail.com">swishlineapp@gmail.com</a> or <a href="https://x.com/swishlineapp" target="_blank" rel="noopener">@swishlineapp</a> on X.</p>
"""

PRIVACY = """
<div class="eyebrow">Privacy</div>
<h1>Privacy policy</h1>
<p><em>Last updated: 14 December 2026</em></p>
<p>swishline is a free statistics website. You can use it without an account, and we don't ask for your name, email address or any other personal details.</p>
<h2>What we collect</h2>
<p>We use Vercel Web Analytics to count visits. It doesn't use cookies and doesn't identify you personally; it records anonymous, aggregated information such as which pages are visited, the referring site, the country and the type of device and browser. We use it only to understand which pages are useful.</p>
<p>If you switch between light and dark mode, your choice is stored in your own browser (local storage) so the site remembers it. It never leaves your device.</p>
<h2>What we don't do</h2>
<p>No accounts, no advertising trackers, no selling or sharing of personal data.</p>
<h2>Hosting and fonts</h2>
<p>The site is hosted by Vercel, whose servers process standard technical data (such as your IP address) to deliver pages, as any website host does. Fonts are served from our own site, not from third parties.</p>
<h2>Your rights</h2>
<p>Under the GDPR you can ask what data relates to you, and ask for it to be corrected or deleted. Because we don't collect personal data, there is usually nothing to retrieve, but you can always contact us at <a href="mailto:swishlineapp@gmail.com">swishlineapp@gmail.com</a>. You can also lodge a complaint with the Belgian Data Protection Authority (<a href="https://www.dataprotectionauthority.be" target="_blank" rel="noopener">dataprotectionauthority.be</a>).</p>
<h2>Changes</h2>
<p>If we add features that handle personal data, such as accounts, we will update this page first.</p>
<h2>Contact</h2>
<p>Questions about privacy or this policy: <a href="mailto:swishlineapp@gmail.com">swishlineapp@gmail.com</a>.</p>
"""

RESPONSIBLE = """
<div class="eyebrow">Play responsibly</div>
<h1>Betting should stay fun.</h1>
<p>swishline shows statistics. It doesn't take bets and doesn't tell you what to bet. Past hit rates don't guarantee anything about tonight. In Belgium you must be 21 or older to gamble, including sports betting. Elsewhere, check your country's legal age.</p>
<h2>Keep it under control</h2>
<ul>
<li>Set a budget before you start, and never chase losses.</li>
<li>Only bet money you can afford to lose. Betting is not a way to make money.</li>
<li>Take breaks, and don't bet when you're stressed, upset or have been drinking.</li>
<li>If betting stops being fun, stop.</li>
</ul>
<h2>Help in Belgium</h2>
<ul>
<li><a href="https://www.gokhulp.be" target="_blank" rel="noopener">gokhulp.be</a>: free, anonymous information, self-test and online help (Dutch).</li>
<li><a href="https://joueurs.aide-en-ligne.be" target="_blank" rel="noopener">joueurs.aide-en-ligne.be</a>: free support and live chat for players (French).</li>
<li>Tele-Onthaal <a href="tel:106">106</a> (Dutch) and Télé-Accueil <a href="tel:107">107</a> (French): someone to talk to, day and night.</li>
<li>Self-exclusion: you can ask to be blocked from all legal gambling in Belgium through the Gaming Commission's EPIS register (<a href="https://www.gamingcommission.be/en/protection-of-players/access-ban" target="_blank" rel="noopener">gamingcommission.be</a>).</li>
</ul>
<h2>Elsewhere</h2>
<p>In the UK: <a href="https://www.begambleaware.org" target="_blank" rel="noopener">BeGambleAware</a> and <a href="https://www.gamstop.co.uk" target="_blank" rel="noopener">GAMSTOP</a>. Elsewhere, look for your national gambling helpline.</p>
"""


def not_found_page(model):
    body = """<article class="prose nf"><div class="eyebrow">404</div><h1>Airball.</h1>
<p>This page doesn't exist, or a player's page moved. Try the search at the top, or go back to <a href="/">tonight's games</a>.</p></article>"""
    return page("Page not found · swishline", body, "Page not found.", model, 0, root="/")


# --------------------------------------------------------------------- write
def photo_credits_html(model):
    """Every player photo on the site with its author and licence (CC BY and CC BY-SA ask for this)."""
    rows = []
    for name in sorted(PHOTOS, key=lambda n: n.split(" ")[-1] + n):
        slug, r = PHOTOS[name]
        rows.append(f'<li><a href="../players/{slug}/">{E(name)}</a>: {photo_credit(name)[len("Photo: "):]}</li>')
    return (f"""<p>Player photos on swishline are free-licensed photos from <a href="https://commons.wikimedia.org/" target="_blank" rel="noopener">Wikimedia Commons</a>,
cropped and resized. They are used to illustrate the stats and don't mean that any player or photographer endorses swishline.
Players without a suitable free photo are shown with their jersey number. Photographers who would like a photo credited differently or removed
can write to <a href="mailto:swishlineapp@gmail.com">swishlineapp@gmail.com</a>.</p>
<h2>Photos ({len(rows)})</h2><ul class="credits">{''.join(rows)}</ul>""")


def write_site(model, root: Path):
    import math
    for t in model.get("trends", []) + model.get("near", []):
        pl = model["players"].get(t["player_id"])
        t["est"] = est_pct(pl, model, t["market"], math.ceil(t["line"])) if pl and t["market"] not in YESNO else None
    for folder in ("players", "games", "trends", "teams", "data/p", "compare", "about", "privacy", "responsible-gambling", "account", "accuracy", "top-calls", "community", "u", "photo-credits"):
        p = root / folder
        if p.exists():
            shutil.rmtree(p)
    (root / "data").mkdir(exist_ok=True)

    def w(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    load_photos(root)
    import track
    sm = track.summary(track.update(model, root, est_pct))
    w(root / "index.html", home_page(model, sm))
    w(root / "trends" / "index.html", trends_page(model))
    w(root / "teams" / "index.html", teams_page(model))
    w(root / "games" / "index.html", games_index(model))
    for t in model.get("team_info", {}).values():
        w(root / "teams" / t["slug"] / "index.html", team_page(t, model))
    w(root / "top-calls" / "index.html", top_calls_page(model, sm))
    w(root / "community" / "index.html", community_page(model))
    w(root / "u" / "index.html", profile_page(model))
    w(root / "accuracy" / "index.html", accuracy_page(model, sm))
    w(root / "about" / "index.html", text_page(model, "about", "About", "What swishline is: a free NBA stats site with every player's game logs, last 10 games, hit rates and streaks. Where the data comes from and how the estimate works.", ABOUT))
    acfg = accounts_cfg()
    w(root / "privacy" / "index.html", text_page(model, "privacy", "Privacy policy", "How swishline handles your data: no cookie tracking, privacy-friendly visitor counts, and what we store if you make a free account.", privacy_html(acfg)))
    if acfg.get("enabled"):
        w(root / "account" / "index.html", account_page(model, acfg))
    w(root / "responsible-gambling" / "index.html", text_page(model, "responsible-gambling", "Play responsibly", "swishline is a stats site and takes no bets. If you do bet elsewhere, here is how to keep it safe and where to find help in Belgium and beyond.", RESPONSIBLE))
    w(root / "photo-credits" / "index.html", text_page(model, "photo-credits", "Photo credits", "Credits and licences for the player photos on swishline. All are free-licensed photos from Wikimedia Commons.", photo_credits_html(model)))
    w(root / "404.html", not_found_page(model))
    base = "https://www.swishline.app/"
    urls = ["", "games/", "trends/", "teams/", "compare/"] + [f"teams/{t['slug']}/" for t in model.get("team_info", {}).values()] + ["top-calls/", "accuracy/", "community/", "about/", "privacy/", "responsible-gambling/"] + \
           [f"players/{model['links'][pid]}/" for pid in model["players"]] + sorted({f"games/{g['slug']}/" for g in model["games"]} | {f"games/{x['slug']}/" for x in model["results"]})
    lastmod = {f"games/{x['slug']}/": (date.fromisoformat(x["date"]) + timedelta(days=1)).isoformat() for x in model["results"]
               if x.get("date") and (date.fromisoformat(x["date"]) + timedelta(days=1)).isoformat() < model["updated"][:10]}
    w(root / "sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
      "".join(f"  <url><loc>{base}{u}</loc><lastmod>{lastmod.get(u, model['updated'][:10])}</lastmod></url>\n" for u in urls) + "</urlset>\n")
    w(root / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n")
    for pid, pl in model["players"].items():
        w(root / "players" / model["links"][pid] / "index.html", player_page(pl, model))
    for g in model["games"]:
        w(root / "games" / g["slug"] / "index.html", game_page(g, model))
    for x in model["results"]:
        w(root / "games" / x["slug"] / "index.html", final_page(x, model))

    index = [{"name": p["name"], "team": p["team"], "slug": model["links"][pid],
              "min": round(sum(e["min"] for e in p["log"][:10]) / len(p["log"][:10]), 1),
              "pts": round(sum(e["pts"] for e in p["log"]) / len(p["log"]), 1)}
             for pid, p in model["players"].items()]
    index.sort(key=lambda x: -x["min"])
    w(root / "data" / "players.json", json.dumps({"updated": model["updated"], "players": index}, separators=(",", ":")))
    # one small file per player: used by Compare and members' followed players
    for pid, pl in model["players"].items():
        nxt = model["next_game"].get(pl["team_id"])
        w(root / "data" / "p" / f"{model['links'][pid]}.json", json.dumps({
            "n": pl["name"], "s": model["links"][pid], "t": pl["team"], "c": color(pl["team"]),
            "num": pl.get("num") or "", "pos": pl.get("pos") or "",
            "inj": (pl.get("inj") or {}).get("status") or "",
            "nx": {"opp": nxt["opp"], "home": nxt["home"], "time": nxt["time"], "slug": nxt["slug"]} if nxt else None,
            "est": est_inputs(pl, model), "cal": [EST["cal_a"], EST["cal_b"]],
            "log": [[e["d"], e["opp"], 1 if e["home"] else 0, e["min"], e["pts"], e["reb"], e["ast"], e["fg3m"], e.get("stl", 0), e.get("blk", 0), e.get("tov", 0)] for e in pl["log"]],
        }, separators=(",", ":")))
    w(root / "compare" / "index.html", compare_page(model))
    try:  # daily ready-to-post graphic; skipped quietly if Pillow isn't installed
        import social
        social.streaks_image(model, color, root / "social")
        social.near_image(model, color, root / "social")
        social.hot_image(model, color, root / "social")
    except ImportError:
        pass
    except Exception as e:
        print("Social image skipped:", e)
    w(root / "data" / "pace.json", json.dumps(pace_usage(model)["games"], separators=(",", ":")))
    w(root / "data" / "trends.json", json.dumps({"updated": model["updated"], "slate_date": model["slate_date"],
                                                 "trends": model["trends"]}, separators=(",", ":")))
