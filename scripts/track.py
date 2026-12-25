"""Track record of the swishline estimate.

Every build, before the first game of the slate tips off, we record the estimate for every player in
tonight's games: points, rebounds, assists, threes and PTS+REB+AST, each at the line just above or below
his last-10 average (the same default line the player page opens on). Once the first game starts the day
is frozen: nothing for that date changes again except the results.

After the games, each call is graded from the box score: "hit", "miss", or "void" if he didn't play.

Each night the 5 strongest overs and the 5 strongest unders are marked as "Top calls" (rank 1-10).

Files: data/track/<slate date>.json, one per night. Finished nights never change, so the history stays small.
"""
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

STATS = ("pts", "reb", "ast", "fg3m", "pra")
LABEL = {"pts": "points", "reb": "rebounds", "ast": "assists", "fg3m": "threes", "pra": "pts+reb+ast"}
SHORT = {"pts": "PTS", "reb": "REB", "ast": "AST", "fg3m": "3PM", "pra": "PRA"}
TOP_N = 10
MIN_GAMES, MIN_MINUTES = 10, 20.0     # enough history, and a real rotation player
SKIP_STATUS = ("out", "doubtful")     # injury report


def _iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def _value(e, k):
    return e["pts"] + e["reb"] + e["ast"] if k == "pra" else e[k]


def _calls_for_slate(model, est_pct):
    """All calls for tonight's slate, as they stand right now."""
    out = []
    for pid, pl in model["players"].items():
        nxt = model["next_game"].get(pl.get("team_id"))
        if not nxt:
            continue
        st = ((pl.get("inj") or {}).get("status") or "").lower()
        if any(s in st for s in SKIP_STATUS):
            continue
        log = [e for e in pl["log"] if e["min"] > 0]
        if len(log) < MIN_GAMES or sum(e["min"] for e in log[:5]) / 5 < MIN_MINUTES:
            continue
        last10 = log[:10]
        for k in STATS:
            avg = sum(_value(e, k) for e in last10) / len(last10)
            line = math.floor(avg) + 0.5
            if k == "fg3m" and line < 1.5:      # 0.5 threes is barely a call
                continue
            p_over = est_pct(pl, model, k, math.floor(line) + 1)
            if p_over is None:
                continue
            side = "o" if p_over >= 50 else "u"
            out.append({
                "id": pid, "s": model["links"][pid], "n": pl["name"], "t": pl["team"], "o": nxt["opp"],
                "h": 1 if nxt["home"] else 0, "g": nxt["slug"], "tip": nxt["time"], "k": k, "l": line,
                "po": p_over, "side": side, "c": p_over if side == "o" else 100 - p_over,
                "v": None, "r": None,
            })
    # top calls: the 5 strongest overs and the 5 strongest unders (from Dec 25; unders come true more often
    # against last-10 lines, so a pure top 10 was nearly all unders), one call per player, then ranked by
    # confidence. If one side has fewer than 5, the other side fills the gap. Ties: bigger stat first, then name.
    order = {k: i for i, k in enumerate(STATS)}
    ranked = sorted(out, key=lambda x: (-x["c"], order[x["k"]], x["n"]))
    seen, picked = set(), []
    for side in ("o", "u"):
        n = 0
        for x in ranked:
            if n >= TOP_N // 2:
                break
            if x["side"] != side or x["id"] in seen:
                continue
            seen.add(x["id"]); picked.append(x); n += 1
    for x in ranked:                      # fill up if a side ran short
        if len(picked) >= TOP_N:
            break
        if x["id"] not in seen:
            seen.add(x["id"]); picked.append(x)
    for rank, x in enumerate(sorted(picked, key=lambda x: (-x["c"], order[x["k"]], x["n"])), 1):
        x["top"] = rank
    return out


def _grade(day, model):
    """Fill in results for calls whose games are over. Returns True if anything changed."""
    finals = {x["slug"] for x in model.get("results", [])}
    gslug = model.get("_gslug") or {x["gid"]: x["slug"] for x in model.get("results", []) if "gid" in x}
    changed = False
    for c in day["calls"]:
        if c["r"] is not None:
            continue
        pl = model["players"].get(c["id"])
        e = None
        if pl:
            e = next((x for x in pl["log"] if gslug.get(x["gid"]) == c["g"]), None)
        if e is not None and e["min"] > 0:
            v = _value(e, c["k"])
            c["v"] = v
            c["r"] = "hit" if ((v > c["l"]) if c["side"] == "o" else (v < c["l"])) else "miss"
            changed = True
        elif c["g"] in finals:
            c["r"] = "void"
            changed = True
    return changed


def update(model, root: Path, est_pct):
    """Record tonight's calls (until the first tip-off) and grade earlier nights. Returns all nights, newest first."""
    folder = root / "data" / "track"
    folder.mkdir(parents=True, exist_ok=True)
    now = _iso(model["updated"])
    slate = model.get("slate_date")
    tips = [_iso(g["time"]) for g in model["next_game"].values() if g.get("time")]
    if slate and tips:
        f = folder / f"{slate}.json"
        day = json.loads(f.read_text()) if f.exists() else None
        if now < min(tips) and (day is None or not day.get("frozen")):
            day = {"date": slate, "recorded": model["updated"], "frozen": False, "calls": _calls_for_slate(model, est_pct)}
            f.write_text(json.dumps(day, separators=(",", ":")))
        elif day is not None and not day.get("frozen"):
            day["frozen"] = True
            f.write_text(json.dumps(day, separators=(",", ":")))
    # grade the last 10 nights; older ones are finished
    nights = []
    for f in sorted(folder.glob("*.json"), reverse=True):
        day = json.loads(f.read_text())
        if f.stem < (now - timedelta(days=10)).date().isoformat():
            nights.append(day)
            continue
        if day.get("date") != slate or day.get("frozen"):
            if not day.get("frozen"):
                day["frozen"] = True
                f.write_text(json.dumps(day, separators=(",", ":")))
            if _grade(day, model):
                f.write_text(json.dumps(day, separators=(",", ":")))
        nights.append(day)
    return nights


def summary(nights):
    """Numbers for the accuracy and top-calls pages."""
    graded = [c for d in nights for c in d["calls"] if c["r"] in ("hit", "miss")]
    buckets = []
    for lo, hi, label in ((50, 60, "50-59%"), (60, 70, "60-69%"), (70, 80, "70-79%"), (80, 90, "80-89%"), (90, 101, "90%+")):
        xs = [c for c in graded if lo <= c["c"] < hi]
        if xs:
            buckets.append({"label": label, "n": len(xs), "said": sum(c["c"] for c in xs) / len(xs),
                            "hit": 100 * sum(c["r"] == "hit" for c in xs) / len(xs)})
    by_stat = []
    for k in STATS:
        xs = [c for c in graded if c["k"] == k]
        if xs:
            by_stat.append({"k": k, "n": len(xs), "said": sum(c["c"] for c in xs) / len(xs),
                            "hit": 100 * sum(c["r"] == "hit" for c in xs) / len(xs)})
    top = [c for d in nights for c in d["calls"] if c.get("top") and c["r"] in ("hit", "miss")]
    first = min((d["date"] for d in nights), default=None)
    return {
        "n": len(graded), "hits": sum(c["r"] == "hit" for c in graded),
        "said": (sum(c["c"] for c in graded) / len(graded)) if graded else None,
        "buckets": buckets, "by_stat": by_stat,
        "top_n": len(top), "top_hits": sum(c["r"] == "hit" for c in top),
        "since": first, "nights": nights,
    }
