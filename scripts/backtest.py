"""Backtest of swishline's hit-chance estimate. Every prediction uses only games before the one predicted.
Run from the repo root: python3 scripts/backtest.py  (fits on the first half of the season, tests on the second)."""
import json, math, statistics, sys
from collections import defaultdict
from datetime import date

def extract_season():
    """Every player game this season, read from the built player pages (run from the repo root)."""
    import glob, html, re
    rows, meta = [], {}
    for f in glob.glob("players/*/index.html"):
        h = open(f, encoding="utf-8").read()
        slug = f.split("/")[1]
        m = re.search(r'<script id="pdata" type="application/json">(.*?)</script>', h, re.S)
        if not m:
            continue
        pos = re.search(r'class="tlink"[^>]*>[^<]*</a> · ([A-Z-]+)', h)
        meta[slug] = {"pos": pos.group(1) if pos else ""}
        rows += [[slug] + e for e in json.loads(m.group(1))["log"]]
    return {"rows": rows, "meta": meta}


D = extract_season()
META = D["meta"]
STATS = ["pts", "reb", "ast", "fg3m", "pra"]
IDX = {"min": 4, "pts": 5, "reb": 6, "ast": 7, "fg3m": 8}


def val(r, k):
    return r[5] + r[6] + r[7] if k == "pra" else r[IDX[k]]


def bucket(pos):
    pos = (pos or "").upper()
    if "C" in pos.split("-"):
        return "C"
    return "G" if pos.startswith(("G", "SG", "PG")) else "F"


rows = [r for r in D["rows"] if r[4] > 0]  # played minutes
by_player = defaultdict(list)
for r in rows:
    by_player[r[0]].append(r)
for v in by_player.values():
    v.sort(key=lambda r: r[1])

# opponent allowed per game per position bucket, built chronologically
games_by_date = sorted({r[1] for r in rows})
allowed = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))   # opp -> bucket -> stat -> sum
opp_games = defaultdict(set)
rows_by_date = defaultdict(list)
for r in rows:
    rows_by_date[r[1]].append(r)


def nb_tail(mu, var, t):
    """P(X >= t) for a count with mean mu and variance var (negative binomial, or Poisson if var <= mu)."""
    if t <= 0:
        return 1.0
    mu = max(mu, 0.05)
    if var <= mu * 1.0001:
        # Poisson
        p, cdf = math.exp(-mu), 0.0
        for k in range(int(t)):
            cdf += p
            p *= mu / (k + 1)
        return max(0.0, min(1.0, 1 - cdf))
    r = mu * mu / (var - mu)
    q = r / (r + mu)
    # pmf(0) = q^r ; pmf(k+1) = pmf(k) * (k + r)/(k+1) * (1-q)
    p = math.exp(r * math.log(q))
    cdf = 0.0
    for k in range(int(t)):
        cdf += p
        p *= (k + r) / (k + 1) * (1 - q)
    return max(0.0, min(1.0, 1 - cdf))


def build_samples():
    """Walk the season by date; for each player-game with 5+ prior games, store features and outcomes."""
    samples = []
    league = defaultdict(lambda: defaultdict(float))  # bucket -> stat -> sum ; plus counts
    league_n = defaultdict(int)
    prior = defaultdict(list)
    for d in games_by_date:
        todays = rows_by_date[d]
        for r in todays:
            slug = r[0]
            hist = prior[slug]
            if len(hist) >= 5:
                b = bucket(META[slug]["pos"])
                opp = r[2]
                n_opp = len(opp_games[opp])
                feats = {"hist": list(hist), "b": b, "home": r[3], "date": d,
                         "b2b": (date.fromisoformat(d) - date.fromisoformat(hist[-1][1])).days == 1,
                         "opp_n": n_opp,
                         "opp": {k: (allowed[opp][b][k] / n_opp) if n_opp else None for k in STATS},
                         "lg": {k: (league[b][k] / league_n[b]) if league_n[b] else None for k in STATS},
                         "actual": {k: val(r, k) for k in STATS}}
                samples.append(feats)
        # after predicting, add today's games to the history
        teams_games = defaultdict(set)
        for r in todays:
            prior[r[0]].append(r)
            b = bucket(META[r[0]]["pos"])
            opp_games[r[2]].add(d + r[2])
            for k in STATS:
                allowed[r[2]][b][k] += val(r, k)
            teams_games[(r[2], b)].add(d)
        # league average allowed per team-game per bucket
        for (opp, b), ds in teams_games.items():
            pass
        for opp in {r[2] for r in todays}:
            for b in ("G", "F", "C"):
                league_n[b] += 1
                for k in STATS:
                    league[b][k] += sum(val(r, k) for r in todays if r[2] == opp and bucket(META[r[0]]["pos"]) == b)
    return samples


def predict(f, k, t, P):
    hist = f["hist"]
    season = hist
    recent = hist[-10:]
    smin = sum(r[4] for r in season) / len(season)
    rmin = sum(r[4] for r in hist[-5:]) / len(hist[-5:])
    pmin = P["wm"] * rmin + (1 - P["wm"]) * smin
    srate = sum(val(r, k) for r in season) / max(1, sum(r[4] for r in season))
    rrate = sum(val(r, k) for r in recent) / max(1, sum(r[4] for r in recent))
    rate = P["wr"] * rrate + (1 - P["wr"]) * srate
    mu = rate * pmin
    # opponent: how much this opponent allows to the position vs league average, shrunk by sample size
    o, lg = f["opp"][k], f["lg"][k]
    if o is not None and lg and f["opp_n"] >= 3:
        shrink = f["opp_n"] / (f["opp_n"] + P["ko"])
        mu *= 1 + shrink * (o / lg - 1)
    mu *= P["home"] if f["home"] else 1 / P["home"]
    if f["b2b"]:
        mu *= P["b2b"]
    # spread: player's own game-to-game variance, blended with a league-style NB variance
    vals = [val(r, k) for r in season]
    pv = statistics.pvariance(vals) if len(vals) > 1 else mu
    smean = sum(vals) / len(vals)
    disp = pv / max(smean, 0.1)  # player's variance-to-mean ratio
    n = len(vals)
    disp = (n * disp + P["kd"] * P["d_" + k]) / (n + P["kd"])
    var = max(mu * 1.0001, disp * mu)
    return nb_tail(mu, var, t)


def lines_for(f, k):
    """Realistic thresholds: just above the player's recent median, plus one step either side."""
    med = statistics.median(val(r, k) for r in f["hist"][-15:])
    t = math.floor(med) + 1
    step = {"pts": 3, "reb": 2, "ast": 2, "fg3m": 1, "pra": 4}[k]
    return [x for x in (t - step, t, t + step) if x >= 1]


def evaluate(samples, P, k_list=STATS, collect=False):
    ll = br = n = 0
    out = []
    for f in samples:
        for k in k_list:
            for t in lines_for(f, k):
                p = min(max(predict(f, k, t, P), 0.01), 0.99)
                y = 1 if f["actual"][k] >= t else 0
                ll -= math.log(p if y else 1 - p)
                br += (p - y) ** 2
                n += 1
                if collect:
                    h10 = sum(1 for r in f["hist"][-10:] if val(r, k) >= t)
                    hs = sum(1 for r in f["hist"] if val(r, k) >= t)
                    out.append((k, p, y, (h10 + 1) / (len(f["hist"][-10:]) + 2), (hs + 1) / (len(f["hist"]) + 2)))
    return ll / n, br / n, n, out


if __name__ == "__main__":
    samples = build_samples()
    samples.sort(key=lambda f: f["date"])
    cut = samples[len(samples) // 2]["date"]
    train = [f for f in samples if f["date"] < cut]
    test = [f for f in samples if f["date"] >= cut]
    print("samples", len(samples), "train", len(train), "test", len(test), "split date", cut)
    P = {"wm": 0.5, "wr": 0.4, "ko": 8, "home": 1.02, "b2b": 0.98, "kd": 10,
         "d_pts": 2.2, "d_reb": 1.6, "d_ast": 1.6, "d_fg3m": 1.2, "d_pra": 2.6}
    # coordinate search on the training half only
    grid = {"wm": [0.3, 0.4, 0.5, 0.6], "wr": [0.0, 0.1, 0.2, 0.3], "ko": [20, 40, 80, 200], "home": [0.99, 1.0, 1.01],
            "b2b": [0.97, 1.0, 1.02], "kd": [10, 20, 40, 80], "d_pts": [2.6, 3.0, 3.6, 4.4], "d_reb": [1.3, 1.6, 2.0],
            "d_ast": [1.3, 1.6, 2.0], "d_fg3m": [1.3, 1.6, 2.0, 2.5], "d_pra": [3.0, 3.4, 4.0, 5.0]}
    for rnd in range(2):
        for key, opts in grid.items():
            best = None
            for v in opts:
                Q = dict(P, **{key: v})
                ll = evaluate(train, Q)[0]
                if best is None or ll < best[0]:
                    best = (ll, v)
            P[key] = best[1]
        print("round", rnd, "train logloss", round(evaluate(train, P)[0], 4), P)
    _, _, _, tr = evaluate(train, P, collect=True)
    def logit(p): return math.log(p / (1 - p))
    best = None
    for a in [x / 100 for x in range(70, 121, 2)]:
        for b in [x / 100 for x in range(-20, 21, 2)]:
            L = 0
            for o in tr:
                q = 1 / (1 + math.exp(-(a * logit(min(max(o[1], .01), .99)) + b)))
                L -= math.log(q if o[2] else 1 - q)
            if best is None or L < best[0]: best = (L, a, b)
    P["cal_a"], P["cal_b"] = best[1], best[2]
    print("calibration a,b (from train):", P["cal_a"], P["cal_b"])
    ll, br, n, out = evaluate(test, P, collect=True)
    out = [(o[0], 1 / (1 + math.exp(-(P["cal_a"] * logit(min(max(o[1], .01), .99)) + P["cal_b"]))), o[2], o[3], o[4]) for o in out]
    def scores(idx):
        L = B = 0
        for o in out:
            p = min(max(o[idx], 0.01), 0.99); y = o[2]
            L -= math.log(p if y else 1 - p); B += (p - y) ** 2
        return round(L / len(out), 4), round(B / len(out), 4)
    print("\nTEST half (never seen in fitting):", n, "predictions")
    print("  model      logloss/brier", scores(1))
    print("  last-10 %  logloss/brier", scores(3))
    print("  season %   logloss/brier", scores(4))
    base = sum(o[2] for o in out) / len(out)
    print("  constant   brier", round(sum((base - o[2]) ** 2 for o in out) / len(out), 4))
    print("\ncalibration (model, test half):")
    bins = defaultdict(list)
    for o in out:
        bins[min(int(o[1] * 10), 9)].append(o[2])
    for b in sorted(bins):
        v = bins[b]
        print(f"  predicted {b*10:>2}-{b*10+10:<3}%  n={len(v):>5}  actual {100*sum(v)/len(v):5.1f}%")
    for k in STATS:
        sub = [o for o in out if o[0] == k]
        Bm = sum((o[1] - o[2]) ** 2 for o in sub) / len(sub)
        B10 = sum((o[3] - o[2]) ** 2 for o in sub) / len(sub)
        print(f"  {k:5} brier model {Bm:.4f} vs last-10 {B10:.4f}")
    print("\nsettings:", P)
