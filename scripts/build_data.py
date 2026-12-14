#!/usr/bin/env python3
"""
Swishline data builder.

Fetches this season's NBA box scores from balldontlie (ALL-STAR plan) and
writes static JSON files that the website reads:

  data/trends.json    tonight's slate + the most consistent player props
  data/players.json   index of every player (for the search box)
  data/p/<id>.json    full season game log for each player

Run locally:  BALLDONTLIE_API_KEY=your_key python scripts/build_data.py
On GitHub it runs automatically (see .github/workflows/update-data.yml).
"""
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    ET = timezone(timedelta(hours=-5))

API = "https://api.balldontlie.io/v1"
PAUSE = 1.1            # ALL-STAR allows 60 requests/minute
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data"

# Stat thresholds used for the trends board ("25+ points" etc.)
MARKETS = {
    "pts":  {"label": "Points",      "lines": [10, 15, 20, 25, 30, 35, 40]},
    "reb":  {"label": "Rebounds",    "lines": [4, 6, 8, 10, 12, 14]},
    "ast":  {"label": "Assists",     "lines": [3, 5, 7, 9, 11, 13]},
    "fg3m": {"label": "3-pointers",  "lines": [1, 2, 3, 4, 5, 6]},
    "pra":  {"label": "Pts+Reb+Ast", "lines": [15, 20, 25, 30, 35, 40, 45, 50]},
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


# --------------------------------------------------------------------- build
def build(rows, teams, slate, slate_date, season, now_utc):
    abbr = {t.get("id"): t.get("abbreviation", "") for t in teams}
    players, seen = {}, set()

    for r in rows:
        g = r.get("game") or {}
        p = r.get("player") or {}
        t = r.get("team") or {}
        pid, gid = p.get("id"), g.get("id")
        if not pid or not gid or (pid, gid) in seen:
            continue
        status = str(g.get("status") or "")
        if status and status.lower() != "final":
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
        }
        pl = players.setdefault(pid, {
            "id": pid,
            "name": f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
            "pos": p.get("position") or "",
            "log": [],
        })
        pl["log"].append(entry)

    for pl in players.values():
        pl["log"].sort(key=lambda e: (e["d"], e["gid"]), reverse=True)
        pl["team_id"] = pl["log"][0]["team_id"]
        pl["team"] = abbr.get(pl["team_id"], "")

    # Tonight's slate
    slate_teams, games_out = {}, []
    for g in slate:
        h, v = team_id_of(g, "home"), team_id_of(g, "visitor")
        tip = g.get("datetime") or g.get("status") or ""
        games_out.append({"home": abbr.get(h, ""), "away": abbr.get(v, ""), "time": tip})
        slate_teams[h] = {"opp": abbr.get(v, ""), "home": True}
        slate_teams[v] = {"opp": abbr.get(h, ""), "home": False}

    # Trends
    def score(c):
        # Consistency first, but reward marks close to the player's average:
        # "25+ points" for a 26 ppg scorer beats "10+ points" for the same player.
        l10 = c["l10"][0] / max(c["l10"][1], 1)
        l20 = c["l20"][0] / max(c["l20"][1], 1)
        closeness = min(c["line"] / max(c["avg10"], 0.1), 1.0)
        return 0.5 * l10 + 0.2 * l20 + 0.3 * closeness

    trends = []
    for pl in players.values():
        if pl["team_id"] not in slate_teams:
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
            for rank, line in enumerate(cfg["lines"]):
                h = hit_counts(vals, line)
                if h["l10"][0] >= TREND_HITS_L10:
                    best = (rank, line, h)
            if not best:
                continue
            rank, line, h = best
            avg10 = sum(vals[:10]) / len(vals[:10])
            if line < 0.6 * avg10:
                continue                  # too easy to be interesting
            cands.append({
                "player_id": pl["id"],
                "name": pl["name"],
                "team": pl["team"],
                "opp": slate_teams[pl["team_id"]]["opp"],
                "home": slate_teams[pl["team_id"]]["home"],
                "market": m,
                "label": cfg["label"],
                "line": line,
                "rank": rank,
                "l5": h["l5"], "l10": h["l10"], "l20": h["l20"], "season": h["season"],
                "avg10": round(sum(vals[:10]) / len(vals[:10]), 1),
                "streak": streak(vals, line),
            })
        cands.sort(key=score, reverse=True)
        trends.extend(cands[:MAX_PER_PLAYER])
    trends.sort(key=score, reverse=True)
    trends = trends[:MAX_TRENDS]
    for c in trends:
        c.pop("rank", None)

    updated = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    trends_doc = {
        "updated": updated,
        "season": season,
        "slate_date": slate_date,
        "games": games_out,
        "trends": trends,
    }

    def avg(log, key):
        return round(sum(stat_value(e, key) if key == "pra" else e[key] for e in log) / len(log), 1)

    index, logs = [], {}
    for pl in sorted(players.values(), key=lambda x: x["name"]):
        log = pl["log"]
        index.append({
            "id": pl["id"], "name": pl["name"], "team": pl["team"], "pos": pl["pos"],
            "gp": len(log), "min": avg(log, "min"), "pts": avg(log, "pts"),
            "reb": avg(log, "reb"), "ast": avg(log, "ast"), "fg3m": avg(log, "fg3m"),
        })
        logs[pl["id"]] = {
            "id": pl["id"], "name": pl["name"], "team": pl["team"], "pos": pl["pos"],
            "updated": updated,
            "cols": ["date", "opp", "home", "min", "pts", "reb", "ast", "fg3m"],
            "log": [[e["d"], e["opp"], 1 if e["home"] else 0, e["min"],
                     e["pts"], e["reb"], e["ast"], e["fg3m"]] for e in log],
        }
    index_doc = {"updated": updated, "season": season, "players": index}
    return trends_doc, index_doc, logs


def write_out(trends_doc, index_doc, logs, out_dir=OUT):
    out_dir.mkdir(parents=True, exist_ok=True)
    pdir = out_dir / "p"
    if pdir.exists():
        shutil.rmtree(pdir)
    pdir.mkdir()
    dump = lambda path, obj: path.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
    dump(out_dir / "trends.json", trends_doc)
    dump(out_dir / "players.json", index_doc)
    for pid, doc in logs.items():
        dump(pdir / f"{pid}.json", doc)


# ---------------------------------------------------------------------- main
def main():
    key = os.environ.get("BALLDONTLIE_API_KEY", "").strip()
    if not key:
        sys.exit("Missing BALLDONTLIE_API_KEY (add it as a GitHub secret).")

    now_utc = datetime.now(timezone.utc)
    now_et = now_utc.astimezone(ET)
    season = now_et.year if now_et.month >= 10 else now_et.year - 1
    print(f"Season {season}-{str(season + 1)[-2:]}, ET date {now_et.date()}")

    teams = api_get("teams", {}, key).get("data") or []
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

    trends_doc, index_doc, logs = build(rows, teams, slate, slate_date, season, now_utc)
    write_out(trends_doc, index_doc, logs)
    print(f"Wrote {len(index_doc['players'])} players and {len(trends_doc['trends'])} trends.")


if __name__ == "__main__":
    main()
