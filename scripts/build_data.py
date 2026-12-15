#!/usr/bin/env python3
"""
Swishline data builder.

Fetches this season's NBA box scores from balldontlie (ALL-STAR plan) and
builds the whole website as static pages:

  index.html, trends/, players/<name>/, games/<matchup>/   (the website)
  data/players.json, data/trends.json                     (search + raw trends)

Run locally:  BALLDONTLIE_API_KEY=your_key python scripts/build_data.py
On GitHub it runs automatically (see .github/workflows/update-data.yml).
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from site_builder import slugify, write_site  # noqa: E402

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    ET = timezone(timedelta(hours=-5))

API = "https://api.balldontlie.io/v1"
PAUSE = 1.1            # ALL-STAR allows 60 requests/minute
ROOT = Path(__file__).resolve().parent.parent

# Stat thresholds used for the trends board ("25+ points" etc.)
MARKETS = {
    "pts":  {"label": "POINTS",        "lines": [10, 15, 20, 25, 30, 35, 40]},
    "reb":  {"label": "REBOUNDS",      "lines": [4, 6, 8, 10, 12, 14]},
    "ast":  {"label": "ASSISTS",       "lines": [3, 5, 7, 9, 11, 13]},
    "fg3m": {"label": "3-POINTERS",    "lines": [1, 2, 3, 4, 5, 6]},
    "pra":  {"label": "PTS+REB+AST",   "lines": [15, 20, 25, 30, 35, 40, 45, 50]},
    # value = number of categories (PTS, REB, AST, STL, BLK) with 10 or more
    "dd":   {"label": "DOUBLE-DOUBLE", "lines": [2]},
    "td":   {"label": "TRIPLE-DOUBLE", "lines": [3]},
}
WINDOWS = (5, 10, 20)
MIN_GAMES = 10          # need at least 10 games played to appear in trends
MIN_MINUTES = 20        # average minutes over last 10 games
TREND_HITS_L10 = 8      # 8 of last 10 = "consistent"
MAX_TRENDS = 40
MAX_PER_PLAYER = 2


# ---------------------------------------------------------------- API helpers
def api_get(path, params, key):
    url = f"{API}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    for attempt in range(6):
        req = urllib.request.Request(
            url, headers={"Authorization": key, "User-Agent": "swishline-data/1.0"}
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.load(resp)
            time.sleep(PAUSE)
            return body
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit(
                    f"balldontlie refused the request ({e.code}) for /{path}. "
                    "Check the BALLDONTLIE_API_KEY secret and that the NBA ALL-STAR plan is active."
                )
            if e.code == 429 or e.code >= 500:
                wait = 15 * (attempt + 1)
                print(f"  {e.code} on /{path}, retrying in {wait}s")
                time.sleep(wait)
                continue
            raise
        except urllib.error.URLError as e:
            wait = 10 * (attempt + 1)
            print(f"  network error ({e.reason}), retrying in {wait}s")
            time.sleep(wait)
    raise RuntimeError(f"Giving up on /{path}")


def fetch_all(path, params, key):
    """Follow balldontlie's cursor pagination and return every row."""
    rows, cursor, page = [], None, 0
    while True:
        p = dict(params)
        p["per_page"] = 100
        if cursor is not None:
            p["cursor"] = cursor
        body = api_get(path, p, key)
        data = body.get("data") or []
        rows.extend(data)
        page += 1
        if page % 20 == 0:
            print(f"  /{path}: {len(rows)} rows so far")
        cursor = (body.get("meta") or {}).get("next_cursor")
        if not cursor or not data:
            return rows


# ------------------------------------------------------------------- parsing
def parse_min(value):
    if value is None:
        return 0.0
    s = str(value).strip()
    if not s:
        return 0.0
    try:
        if ":" in s:
            mins, secs = s.split(":", 1)
            return int(mins or 0) + int(secs or 0) / 60
        return float(s)
    except ValueError:
        return 0.0


def num(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return 0


def stat_value(game, market):
    if market == "pra":
        return game["pts"] + game["reb"] + game["ast"]
    if market in ("dd", "td"):
        return sum(1 for k in ("pts", "reb", "ast", "stl", "blk") if game.get(k, 0) >= 10)
    return game[market]


def hit_counts(values, threshold):
    """values are most-recent-first. Returns {window: [hits, games]}."""
    out = {}
    for w in WINDOWS:
        sub = values[:w]
        out[f"l{w}"] = [sum(1 for v in sub if v >= threshold), len(sub)]
    out["season"] = [sum(1 for v in values if v >= threshold), len(values)]
    return out


def streak(values, threshold):
    n = 0
    for v in values:
        if v >= threshold:
            n += 1
        else:
            break
    return n


def team_id_of(game, side):
    team = game.get(f"{side}_team") or {}
    return team.get("id") or game.get(f"{side}_team_id")


# ------------------------------------------------------- birth dates (Wikidata)
WIKIDATA_QUERY = """
SELECT ?p ?name ?dob WHERE {
  { ?p wdt:P3647 ?nba } UNION { ?p wdt:P2685 ?bref }
  ?p wdt:P569 ?dob ; rdfs:label ?name .
  FILTER(LANG(?name) = "en")
  FILTER(YEAR(?dob) >= 1975)
}"""


def name_key(name):
    import unicodedata, re
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z ]", "", n)
    return " ".join(w for w in n.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def _birthdates_by_name(wanted_names, have):
    """Second pass: look up players still missing by their exact name (label or alias),
    limited to people whose occupation is basketball player. Skips names shared by two people."""
    missing = sorted({n for n in wanted_names if n and name_key(n) not in have})
    out = {}
    for i in range(0, len(missing), 150):
        chunk = missing[i:i + 150]
        values = " ".join('"' + n.replace('\\', '').replace('"', '') + '"@en' for n in chunk)
        q = ("SELECT ?p ?name ?dob WHERE { VALUES ?name { " + values + " } "
             "?p rdfs:label|skos:altLabel ?name ; wdt:P106 wd:Q3665646 ; wdt:P569 ?dob . "
             "FILTER(YEAR(?dob) >= 1975) }")
        req = urllib.request.Request(
            "https://query.wikidata.org/sparql",
            data=urllib.parse.urlencode({"query": q, "format": "json"}).encode(),
            headers={"Accept": "application/sparql-results+json",
                     "Content-Type": "application/x-www-form-urlencoded",
                     "User-Agent": "SwishlineBot/1.0 (https://swishline.app; swishlineapp@gmail.com)"})
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                rows = json.load(resp)["results"]["bindings"]
        except Exception as e:
            print(f"  Wikidata name lookup failed ({e})")
            continue
        found = {}
        for r in rows:
            found.setdefault(name_key(r["name"]["value"]), {}).setdefault(r["p"]["value"], []).append(r["dob"]["value"][:10])
        for key, items in found.items():
            if len(items) == 1:
                dobs = next(iter(items.values()))
                full = [d for d in dobs if not d.endswith("-01-01")] or dobs
                out[key] = max(set(full), key=full.count)
        time.sleep(1)
    print(f"Birth dates found by name: {len(out)} of {len(missing)} missing")
    return out


def _wiki_get(url, params):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={
        "User-Agent": "SwishlineBot/1.0 (https://swishline.app; swishlineapp@gmail.com)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def _birthdates_via_wikipedia(wanted_names, have):
    """Third pass: Wikipedia article title -> its Wikidata item -> birth date (P569),
    only for basketball players (P106 = Q3665646). Skips disambiguation pages."""
    missing = sorted({n for n in wanted_names if n and name_key(n) not in have})
    out = {}
    for i in range(0, len(missing), 50):
        chunk = missing[i:i + 50]
        try:
            q = _wiki_get("https://en.wikipedia.org/w/api.php", {
                "action": "query", "titles": "|".join(chunk), "prop": "pageprops",
                "ppprop": "wikibase_item|disambiguation", "redirects": 1, "format": "json"})["query"]
        except Exception as e:
            print(f"  Wikipedia lookup failed ({e})")
            continue
        # map the title Wikipedia ended up on back to the name we asked for
        back = {n: n for n in chunk}
        for step in q.get("normalized", []) + q.get("redirects", []):
            for n, cur in list(back.items()):
                if cur == step["from"]:
                    back[n] = step["to"]
        item_for = {}
        for page in q.get("pages", {}).values():
            props = page.get("pageprops", {})
            if "disambiguation" in props or "wikibase_item" not in props:
                continue
            for n, title in back.items():
                if title == page.get("title"):
                    item_for[n] = props["wikibase_item"]
        if not item_for:
            continue
        try:
            ents = _wiki_get("https://www.wikidata.org/w/api.php", {
                "action": "wbgetentities", "ids": "|".join(sorted(set(item_for.values()))),
                "props": "claims", "format": "json"})["entities"]
        except Exception as e:
            print(f"  Wikidata entity lookup failed ({e})")
            continue
        for n, qid in item_for.items():
            claims = ents.get(qid, {}).get("claims", {})
            jobs = {c["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for c in claims.get("P106", [])}
            if "Q3665646" not in jobs:
                continue
            for c in claims.get("P569", []):
                t = c["mainsnak"].get("datavalue", {}).get("value", {}).get("time", "")
                if len(t) >= 11 and c["mainsnak"]["datavalue"]["value"].get("precision", 0) >= 11:
                    out[name_key(n)] = t[1:11]
                    break
        time.sleep(1)
    print(f"Birth dates via Wikipedia: {len(out)} of {len(missing)} still missing")
    return out


def fetch_birthdates(cache_path, wanted_names=()):
    """Birth dates of NBA players from Wikidata (CC0). Falls back to the saved copy."""
    cached = {}
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
        except ValueError:
            cached = {}
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": WIKIDATA_QUERY, "format": "json"})
    req = urllib.request.Request(url, headers={
        "Accept": "application/sparql-results+json",
        "User-Agent": "SwishlineBot/1.0 (https://swishline.app; swishlineapp@gmail.com)"})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            rows = json.load(resp)["results"]["bindings"]
    except Exception as e:  # network, timeout, bad JSON: keep yesterday's data
        print(f"  Wikidata unavailable ({e}); using {len(cached)} saved birth dates")
        return cached
    found = {}   # name -> {wikidata item -> [birth dates]}
    for r in rows:
        key, dob = name_key(r["name"]["value"]), r["dob"]["value"][:10]
        found.setdefault(key, {}).setdefault(r["p"]["value"], []).append(dob)
    dates = {}
    for key, items in found.items():
        if len(items) != 1:
            continue          # two different people share this name -> skip rather than guess
        dobs = next(iter(items.values()))
        # one person, several entries: prefer a full date over a year-only "-01-01" value
        full = [d for d in dobs if not d.endswith("-01-01")] or dobs
        dates[key] = max(set(full), key=full.count)
    dates.update(_birthdates_by_name(wanted_names, set(dates)))
    dates.update(_birthdates_via_wikipedia(wanted_names, set(dates)))
    if len(dates) < 200:   # suspiciously small answer: keep the saved copy
        print(f"  Wikidata returned only {len(dates)} names; using saved copy")
        return cached or dates
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(dates, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    print(f"Birth dates from Wikidata: {len(dates)}")
    return dates


# --------------------------------------------------------------------- build
def build(rows, teams, slate, slate_date, season, now_utc, bios=None, birthdates=None, injuries=None):
    bios = bios or {}
    injuries = injuries or {}
    birthdates = birthdates or {}
    abbr = {t.get("id"): t.get("abbreviation", "") for t in teams}
    # balldontlie also lists historical teams (e.g. the 1940s Washington Capitols) that reuse
    # an abbreviation. Current franchises have the lowest ids, so let them win.
    names = {t.get("abbreviation", ""): t.get("full_name") or t.get("abbreviation", "")
             for t in sorted(teams, key=lambda t: t.get("id") or 0, reverse=True)}
    team_info = {}
    for t in sorted(teams, key=lambda t: t.get("id") or 0, reverse=True):
        ab = t.get("abbreviation", "")
        if ab and (t.get("conference") or "").strip() and (t.get("division") or "").strip():
            team_info[ab] = {"id": t.get("id"), "abbr": ab, "name": t.get("full_name") or ab,
                             "city": t.get("city", ""), "conf": t.get("conference", ""),
                             "div": t.get("division", ""), "slug": slugify(t.get("full_name") or ab)}
    players, seen, games_seen = {}, set(), {}

    for r in rows:
        g = r.get("game") or {}
        p = r.get("player") or {}
        t = r.get("team") or {}
        pid, gid = p.get("id"), g.get("id")
        if not pid or not gid:
            continue
        status = str(g.get("status") or "")
        if status and status.lower() != "final":
            continue
        if gid not in games_seen and g.get("home_team_id") and g.get("visitor_team_id"):
            games_seen[gid] = {
                "date": str(g.get("date") or "")[:10],
                "home": abbr.get(g.get("home_team_id"), ""),
                "away": abbr.get(g.get("visitor_team_id"), ""),
                "home_pts": num(g.get("home_team_score")),
                "away_pts": num(g.get("visitor_team_score")),
                "gid": gid,
            }
        if (pid, gid) in seen:
            continue
        mins = parse_min(r.get("min"))
        if mins <= 0:
            continue                      # did not play
        seen.add((pid, gid))

        team_id = t.get("id") or p.get("team_id")
        home = team_id == g.get("home_team_id")
        opp_id = g.get("visitor_team_id") if home else g.get("home_team_id")
        entry = {
            "d": str(g.get("date") or "")[:10],
            "gid": gid,
            "team_id": team_id,
            "opp": abbr.get(opp_id, ""),
            "home": home,
            "min": round(mins),
            "pts": num(r.get("pts")),
            "reb": num(r.get("reb")),
            "ast": num(r.get("ast")),
            "fg3m": num(r.get("fg3m")),
            "stl": num(r.get("stl")),
            "blk": num(r.get("blk")),
            "fga": num(r.get("fga")),          # shot attempts, free throws, offensive rebounds and turnovers:
            "fta": num(r.get("fta")),          # used for pace (possessions) and usage rate
            "oreb": num(r.get("oreb")),
            "tov": num(r.get("turnover")),
        }
        pl = players.setdefault(pid, {
            "id": pid,
            "name": f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
            "pos": p.get("position") or "",
            "num": str(p.get("jersey_number") or "").strip(),
            "log": [],
        })
        if p.get("jersey_number") not in (None, ""):
            pl["num"] = str(p["jersey_number"]).strip()   # keep the most recent number
        pl["log"].append(entry)

    # Player bio: from the active-players list, else from the player object in the box scores
    bio_src = {r.get("player", {}).get("id"): r.get("player", {}) for r in rows if r.get("player")}
    for pid, pl in players.items():
        b = {**bio_src.get(pid, {}), **{k: v for k, v in bios.get(pid, {}).items() if v not in (None, "")}}
        pl["bio"] = {k: b.get(k) for k in ("height", "weight", "country", "college",
                                            "draft_year", "draft_round", "draft_number")}
        dob = birthdates.get(name_key(pl["name"]))
        if dob:
            try:
                y, m, d = (int(x) for x in dob.split("-"))
                today = now_utc.date()
                pl["bio"]["age"] = today.year - y - ((today.month, today.day) < (m, d))
                pl["bio"]["born"] = dob
            except ValueError:
                pass
        if b.get("jersey_number") not in (None, ""):
            pl["num"] = str(b["jersey_number"]).strip()

    for pid, pl in players.items():
        pl["inj"] = injuries.get(pid)

    for pl in players.values():
        pl["log"].sort(key=lambda e: (e["d"], e["gid"]), reverse=True)
        pl["team_id"] = pl["log"][0]["team_id"]
        pl["team"] = abbr.get(pl["team_id"], "")

    # Results and team records
    results = sorted(games_seen.values(), key=lambda x: x["date"], reverse=True)
    results = [x for x in results if x["home_pts"] or x["away_pts"]]
    for x in results:
        x["slug"] = f"{x['date']}-{x['away']}-at-{x['home']}".lower()
    record = {}
    for x in results:
        home_won = x["home_pts"] > x["away_pts"]
        for team, won in ((x["home"], home_won), (x["away"], not home_won)):
            w, l = record.get(team, (0, 0))
            record[team] = (w + 1, l) if won else (w, l + 1)

    def rec(team):
        return "{}-{}".format(*record[team]) if team in record else ""

    # Unique, readable page links for players
    links, used = {}, set()
    for pid, pl in sorted(players.items(), key=lambda kv: -len(kv[1]["log"])):
        slug = slugify(pl["name"])
        if slug in used:
            slug = f"{slug}-{pid}"
        used.add(slug)
        links[pid] = slug

    # Tonight's slate
    slate_teams, games_out, next_game = {}, [], {}
    for g in slate:
        h, v = team_id_of(g, "home"), team_id_of(g, "visitor")
        ha, va = abbr.get(h, ""), abbr.get(v, "")
        tip = tip_iso(g, slate_date)
        slug = f"{slate_date or ''}-{va}-at-{ha}".lower()
        games_out.append({
            "slug": slug, "home": ha, "away": va, "home_id": h, "away_id": v,
            "home_name": names.get(ha, ha), "away_name": names.get(va, va),
            "home_rec": rec(ha), "away_rec": rec(va), "time": tip, "n_trends": 0,
        })
        slate_teams[h] = {"opp": va, "home": True}
        slate_teams[v] = {"opp": ha, "home": False}
        next_game[h] = {"slug": slug, "opp": va, "home": True, "time": tip}
        next_game[v] = {"slug": slug, "opp": ha, "home": False, "time": tip}

    # Trends
    def score(c):
        # Consistency first, but reward marks close to the player's average:
        # "25+ points" for a 26 ppg scorer beats "10+ points" for the same player.
        l10 = c["l10"][0] / max(c["l10"][1], 1)
        l20 = c["l20"][0] / max(c["l20"][1], 1)
        closeness = min(c["line"] / max(c["avg10"], 0.1), 1.0)
        return 0.5 * l10 + 0.2 * l20 + 0.3 * closeness

    def is_out(pl):
        st = ((pl.get("inj") or {}).get("status") or "").lower()
        return st.startswith("out")

    trends = []
    for pl in players.values():
        if pl["team_id"] not in slate_teams or is_out(pl):
            continue
        log = pl["log"]
        if len(log) < MIN_GAMES:
            continue
        last10 = log[:10]
        if sum(e["min"] for e in last10) / len(last10) < MIN_MINUTES:
            continue
        cands = []
        for m, cfg in MARKETS.items():
            vals = [stat_value(e, m) for e in log]
            best = None
            for line in cfg["lines"]:
                h = hit_counts(vals, line)
                if h["l10"][0] >= TREND_HITS_L10:
                    best = (line, h)
            if not best:
                continue
            line, h = best
            avg10 = sum(vals[:10]) / len(vals[:10])
            if m not in ("dd", "td") and line < 0.6 * avg10:
                continue                  # too easy to be interesting
            cands.append({
                "player_id": pl["id"], "name": pl["name"], "team": pl["team"], "num": pl.get("num", ""),
                "inj": (pl.get("inj") or {}).get("status", ""), "kind": "streak",
                "opp": slate_teams[pl["team_id"]]["opp"], "home": slate_teams[pl["team_id"]]["home"],
                "market": m, "label": cfg["label"], "line": line,
                "l5": h["l5"], "l10": h["l10"], "l20": h["l20"], "season": h["season"],
                "avg10": round(avg10, 1), "streak": streak(vals, line),
                "last10": vals[:10][::-1],      # oldest -> newest, for the form boxes
            })
        cands.sort(key=score, reverse=True)
        trends.extend(cands[:MAX_PER_PLAYER])
    trends.sort(key=score, reverse=True)
    trends = trends[:MAX_TRENDS]
    for g in games_out:
        g["n_trends"] = sum(1 for t in trends if t["team"] in (g["home"], g["away"]))

    # Near the line: a realistic line at each player's recent median, rounded to .5 above it
    import math, statistics
    NEAR_L10, NEAR_L20 = 6, 0.55
    NEAR_MIN = {"pts": 9.5, "reb": 3.5, "ast": 2.5, "fg3m": 1.5, "pra": 14.5}
    near = []
    for pl in players.values():
        if pl["team_id"] not in slate_teams or is_out(pl):
            continue
        log = pl["log"]
        if len(log) < MIN_GAMES or sum(e["min"] for e in log[:10]) / 10 < MIN_MINUTES:
            continue
        cands = []
        for m, low in NEAR_MIN.items():
            vals = [stat_value(e, m) for e in log]
            line = math.floor(statistics.median(vals[:15])) + 0.5
            if line < low:
                continue
            h = hit_counts(vals, line)
            if h["l10"][0] < NEAR_L10 or h["l20"][0] / max(h["l20"][1], 1) < NEAR_L20:
                continue
            cands.append({
                "player_id": pl["id"], "name": pl["name"], "team": pl["team"], "num": pl.get("num", ""),
                "inj": (pl.get("inj") or {}).get("status", ""), "kind": "near",
                "opp": slate_teams[pl["team_id"]]["opp"], "home": slate_teams[pl["team_id"]]["home"],
                "market": m, "label": MARKETS[m]["label"], "line": line,
                "l5": h["l5"], "l10": h["l10"], "l20": h["l20"], "season": h["season"],
                "avg10": round(sum(vals[:10]) / 10, 1), "streak": streak(vals, line),
                "last10": vals[:10][::-1],
            })
        cands.sort(key=lambda c: (c["l10"][0], c["l20"][0] / max(c["l20"][1], 1), c["l5"][0]), reverse=True)
        near.extend(cands[:2])
    near.sort(key=lambda c: (c["l10"][0], c["l20"][0] / max(c["l20"][1], 1), c["l5"][0], c["avg10"]), reverse=True)
    near = near[:40]

    # With / without: how each player does when a key teammate did not play
    by_team = {}
    for pl in players.values():
        by_team.setdefault(pl["team_id"], []).append(pl)
    def avg_min10(q):
        sub = [e["min"] for e in q["log"][:10]]
        return sum(sub) / len(sub) if sub else 0
    for pl in players.values():
        tid = pl["team_id"]
        mine = [e for e in pl["log"] if e["team_id"] == tid]
        mates = sorted((q for q in by_team.get(tid, []) if q is not pl and avg_min10(q) >= 22),
                       key=avg_min10, reverse=True)[:5]
        rows_ww = []
        for q in mates:
            played = {e["gid"] for e in q["log"] if e["team_id"] == tid}
            w = [e for e in mine if e["gid"] in played]
            wo = [e for e in mine if e["gid"] not in played]
            if len(w) < 2 or len(wo) < 2:
                continue
            avg = lambda es, k: round(sum((x["pts"] + x["reb"] + x["ast"]) if k == "pra" else x[k] for x in es) / len(es), 1)
            rows_ww.append({"id": q["id"], "name": q["name"], "num": q.get("num", ""), "team": q["team"],
                            "n_with": len(w), "n_without": len(wo),
                            **{f"{k}_w": avg(w, k) for k in ("min", "pts", "reb", "ast", "pra")},
                            **{f"{k}_wo": avg(wo, k) for k in ("min", "pts", "reb", "ast", "pra")}})
        pl["ww"] = rows_ww

    return {
        "near": near,
        "updated": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "season": season,
        "slate_date": slate_date,
        "games": games_out,
        "trends": trends,
        "players": players,
        "links": links,
        "results": results,
        "next_game": next_game,
        "team_names": names,
        "team_info": {ab: ti for ab, ti in team_info.items() if ab in record or any(p["team"] == ab for p in players.values())},
    }


def tip_iso(g, fallback_day=""):
    """Tip-off as a full UTC timestamp, so every visitor's browser can show it in their own timezone.
    Falls back to turning a US Eastern time like '7:30 pm ET' into one, using the game date."""
    dt = (g.get("datetime") or "").strip()
    if dt:
        return dt
    status = str(g.get("status") or "").strip()
    m = re.match(r"^(\d{1,2}):(\d{2})\s*([ap])\.?m\.?\s*(ET|EST|EDT)?$", status, re.I)
    day = str(g.get("date") or fallback_day or "")[:10]
    if m and day:
        from zoneinfo import ZoneInfo
        h, mi = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0), int(m.group(2))
        try:
            local = datetime.fromisoformat(day).replace(hour=h, minute=mi, tzinfo=ZoneInfo("America/New_York"))
            return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    return status


# ---------------------------------------------------------------------- main
def ping_accounts():
    """Keeps the free Supabase project awake (it pauses after a quiet week) and logs the member count."""
    try:
        cfg = json.loads((Path(__file__).parent / "accounts.json").read_text())
        url, key = cfg.get("supabase_url"), cfg.get("supabase_anon_key")
        if not (url and key):
            return
        req = urllib.request.Request(url.rstrip("/") + "/rest/v1/rpc/member_count", data=b"{}", method="POST",
                                     headers={"apikey": key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            print("Swishline members:", r.read().decode()[:40])
    except Exception as e:  # never break the data update over this
        print("Accounts ping skipped:", e)


def main():
    key = os.environ.get("BALLDONTLIE_API_KEY", "").strip()
    if not key:
        sys.exit("Missing BALLDONTLIE_API_KEY (add it as a GitHub secret).")

    now_utc = datetime.now(timezone.utc)
    now_et = now_utc.astimezone(ET)
    season = now_et.year if now_et.month >= 10 else now_et.year - 1
    print(f"Season {season}-{str(season + 1)[-2:]}, ET date {now_et.date()}")

    teams = api_get("teams", {}, key).get("data") or []

    bios = {}
    try:
        bios = {p["id"]: p for p in fetch_all("players/active", {}, key) if p.get("id")}
        print(f"Active players: {len(bios)}")
    except (RuntimeError, urllib.error.HTTPError) as e:
        print(f"  skipped player bios: {e}")
    print(f"Teams: {len(teams)}")

    rows = []
    for season_type in ("regular", "ist"):
        try:
            part = fetch_all("stats", {"seasons[]": [season], "season_type": season_type}, key)
            print(f"Stats ({season_type}): {len(part)} rows")
            rows.extend(part)
        except (RuntimeError, urllib.error.HTTPError) as e:
            print(f"  skipped {season_type}: {e}")

    slate_date, slate = None, []
    for add in range(0, 4):
        d = (now_et.date() + timedelta(days=add)).isoformat()
        games = fetch_all("games", {"dates[]": [d]}, key)
        if games:
            slate_date, slate = d, games
            break
    print(f"Slate: {slate_date} with {len(slate)} games")

    wanted = {f"{(r.get('player') or {}).get('first_name', '')} {(r.get('player') or {}).get('last_name', '')}".strip() for r in rows}
    birthdates = fetch_birthdates(ROOT / "data" / "birthdates.json", wanted)

    injuries = {}
    try:
        for r in fetch_all("player_injuries", {}, key):
            pid = (r.get("player") or {}).get("id")
            # "Available" means cleared to play, so it is not an injury
            if pid and (r.get("status") or "").strip().lower() not in ("", "available", "active"):
                injuries[pid] = {"status": (r.get("status") or "").strip(), "ret": (r.get("return_date") or "").strip()}
        print(f"Injuries: {len(injuries)}")
    except (RuntimeError, urllib.error.HTTPError) as e:
        print(f"  skipped injuries: {e}")
    model = build(rows, teams, slate, slate_date, season, now_utc, bios, birthdates, injuries)
    write_site(model, ROOT)
    ping_accounts()
    print(f"Built {len(model['players'])} player pages, {len(model['games'])} game pages, "
          f"{len(model['trends'])} trends.")


if __name__ == "__main__":
    main()
