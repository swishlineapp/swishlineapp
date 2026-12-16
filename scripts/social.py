"""Daily ready-to-post graphic: tonight's longest streaks (1080x1350, for TikTok photo posts, Instagram and X).

Written to social/streaks.png (always today's) and social/<date>-streaks.png. Needs Pillow; the site build
skips this quietly when Pillow is missing.
"""
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).parent / "fonts"
W, H = 1080, 1350
BG, CARD, LINE = (14, 14, 20), (25, 24, 34), (48, 45, 66)
WHITE, MUTED, VIOLET, VIOLET_L, GREEN = (255, 255, 255), (165, 161, 184), (109, 59, 255), (139, 102, 255), (34, 197, 94)


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def fit(draw, text, fnt_name, size, max_w):
    """Largest font size up to `size` at which text fits in max_w."""
    while size > 18:
        f = font(fnt_name, size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return font(fnt_name, size)


def light(rgb):
    r, g, b = rgb
    return (0.299 * r + 0.587 * g + 0.114 * b) > 170


def _canvas():
    img = Image.new("RGB", (W, H), BG)
    glow = Image.new("RGB", (W, H), BG)
    gd = ImageDraw.Draw(glow)
    for i in range(40, 0, -1):
        a = i / 40
        c = tuple(int(BG[k] + (VIOLET[k] - BG[k]) * (1 - a) * 0.55) for k in range(3))
        gd.ellipse((W - 260 - i * 14, -260 - i * 14, W + 260 + i * 14, 260 + i * 14), fill=c)
    return Image.blend(img, glow, 1.0)


def near_image(model, color, out_dir):
    """Tonight's 'right on the edge' players: a realistic mark at their recent median, cleared in most recent games."""
    rows, seen = [], set()
    for t in model.get("near", []):
        if t["player_id"] in seen:
            continue
        seen.add(t["player_id"])
        rows.append(t)
        if len(rows) == 5:
            break
    if not rows:
        return None
    img = _canvas()
    d = ImageDraw.Draw(img)
    x0 = 72
    ys = font("YesevaOne.ttf", 64)
    d.text((x0, 64), "swish", font=ys, fill=VIOLET_L)
    d.text((x0 + d.textlength("swish", font=ys), 64), "line", font=ys, fill=WHITE)
    slate = model.get("slate_date") or date.today().isoformat()
    day = date.fromisoformat(slate).strftime("%A %B %-d").upper()
    d.text((x0, 182), day, font=font("DMSans-800.ttf", 30), fill=VIOLET_L)
    d.text((x0, 222), "Right on the edge tonight", font=font("DMSans-800.ttf", 64), fill=WHITE)
    y, rh, gap = 340, 150, 18
    for t in rows:
        d.rounded_rectangle((x0 - 16, y, W - x0 + 16, y + rh), radius=28, fill=CARD, outline=LINE, width=2)
        tc = hex_rgb(color(t["team"]))
        cx, cy, r = x0 + 50, y + rh // 2, 44
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=tc)
        num = str(t.get("num") or "").strip()[:3] or "".join(w[0] for w in t["name"].split()[:2]).upper()
        d.text((cx, cy + 2), num, font=font("DMSans-800.ttf", 38 if len(num) < 3 else 30), fill=(14, 14, 20) if light(tc) else WHITE, anchor="mm")
        tx, right = cx + r + 26, W - x0 - 190
        d.text((tx, y + 22), t["name"], font=fit(d, t["name"], "DMSans-700.ttf", 42, right - tx), fill=WHITE)
        mark = f"{int(t['line'] + 0.5)}+ {t['label']}"
        d.text((tx, y + 76), mark, font=fit(d, mark, "DMSans-800.ttf", 28, right - tx), fill=VIOLET_L)
        sub = f"{t['team']} {'vs' if t['home'] else '@'} {t['opp']}  ·  avg {t['avg10']} last 10"
        d.text((tx, y + 112), sub, font=fit(d, sub, "DMSans-700.ttf", 23, right - tx), fill=MUTED)
        sx = W - x0 - 10
        h, n = t["l10"]
        d.text((sx, y + 22), f"{h}/{n}", font=font("DMSans-800.ttf", 64), fill=VIOLET_L, anchor="ra")
        d.text((sx, y + 100), "LAST 10", font=font("DMSans-800.ttf", 22), fill=MUTED, anchor="ra")
        y += rh + gap
    d.text((x0, H - 150), "Every player's game logs, free:", font=font("DMSans-700.ttf", 32), fill=MUTED)
    d.text((x0, H - 106), "swishline.app", font=font("DMSans-800.ttf", 52), fill=WHITE)
    out_dir.mkdir(parents=True, exist_ok=True)
    img.save(out_dir / "near.png")
    img.save(out_dir / f"{slate}-near.png")
    for old in sorted(out_dir.glob("20*-near.png"))[:-14]:
        old.unlink()
    return out_dir / "near.png"


def hot_image(model, color, out_dir):
    """Heating up: players in tonight's games scoring furthest above their season average over the last 5."""
    rows = []
    for pl in model["players"].values():
        nxt = model["next_game"].get(pl["team_id"])
        log = [e for e in pl["log"] if e["min"] > 0]
        if not nxt or len(log) < 10:
            continue
        if sum(e["min"] for e in log) / len(log) < 20:
            continue
        season = sum(e["pts"] for e in log) / len(log)
        last5 = sum(e["pts"] for e in log[:5]) / 5
        if last5 - season >= 3:
            rows.append((last5 - season, last5, season, pl, nxt))
    rows.sort(key=lambda r: -r[0])
    rows = rows[:5]
    if len(rows) < 3:
        return None
    img = _canvas()
    d = ImageDraw.Draw(img)
    x0 = 72
    ys = font("YesevaOne.ttf", 64)
    d.text((x0, 64), "swish", font=ys, fill=VIOLET_L)
    d.text((x0 + d.textlength("swish", font=ys), 64), "line", font=ys, fill=WHITE)
    slate = model.get("slate_date") or date.today().isoformat()
    day = date.fromisoformat(slate).strftime("%A %B %-d").upper()
    d.text((x0, 182), day, font=font("DMSans-800.ttf", 30), fill=VIOLET_L)
    d.text((x0, 222), "Heating up 🔥".replace(" 🔥", ""), font=font("DMSans-800.ttf", 68), fill=WHITE)
    y, rh, gap = 340, 150, 18
    for diff, l5, sea, pl, nxt in rows:
        d.rounded_rectangle((x0 - 16, y, W - x0 + 16, y + rh), radius=28, fill=CARD, outline=LINE, width=2)
        tc = hex_rgb(color(pl["team"]))
        cx, cy, r = x0 + 50, y + rh // 2, 44
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=tc)
        num = str(pl.get("num") or "").strip()[:3] or "".join(w[0] for w in pl["name"].split()[:2]).upper()
        d.text((cx, cy + 2), num, font=font("DMSans-800.ttf", 38 if len(num) < 3 else 30), fill=(14, 14, 20) if light(tc) else WHITE, anchor="mm")
        tx, right = cx + r + 26, W - x0 - 190
        d.text((tx, y + 22), pl["name"], font=fit(d, pl["name"], "DMSans-700.ttf", 42, right - tx), fill=WHITE)
        line1 = f"{l5:.1f} PPG last 5"
        d.text((tx, y + 76), line1, font=fit(d, line1, "DMSans-800.ttf", 28, right - tx), fill=VIOLET_L)
        sub = f"{pl['team']} {'vs' if nxt['home'] else '@'} {nxt['opp']}  ·  {sea:.1f} season"
        d.text((tx, y + 112), sub, font=fit(d, sub, "DMSans-700.ttf", 23, right - tx), fill=MUTED)
        sx = W - x0 - 10
        d.text((sx, y + 22), f"+{diff:.1f}", font=font("DMSans-800.ttf", 60), fill=GREEN, anchor="ra")
        d.text((sx, y + 100), "VS SEASON", font=font("DMSans-800.ttf", 22), fill=MUTED, anchor="ra")
        y += rh + gap
    d.text((x0, H - 150), "Every player's game logs, free:", font=font("DMSans-700.ttf", 32), fill=MUTED)
    d.text((x0, H - 106), "swishline.app", font=font("DMSans-800.ttf", 52), fill=WHITE)
    out_dir.mkdir(parents=True, exist_ok=True)
    img.save(out_dir / "hot.png")
    img.save(out_dir / f"{slate}-hot.png")
    for old in sorted(out_dir.glob("20*-hot.png"))[:-14]:
        old.unlink()
    return out_dir / "hot.png"


def streaks_image(model, color, out_dir):
    trends = sorted(model.get("trends", []), key=lambda t: t["streak"], reverse=True)
    rows, seen = [], set()
    for t in trends:
        if t["player_id"] in seen or t["streak"] < 3:
            continue
        seen.add(t["player_id"])
        rows.append(t)
        if len(rows) == 5:
            break
    if not rows:
        return None

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # soft violet glow in the corner
    glow = Image.new("RGB", (W, H), BG)
    gd = ImageDraw.Draw(glow)
    for i in range(40, 0, -1):
        a = i / 40
        c = tuple(int(BG[k] + (VIOLET[k] - BG[k]) * (1 - a) * 0.55) for k in range(3))
        gd.ellipse((W - 260 - i * 14, -260 - i * 14, W + 260 + i * 14, 260 + i * 14), fill=c)
    img = Image.blend(img, glow, 1.0)
    d = ImageDraw.Draw(img)

    x0 = 72
    ys = font("YesevaOne.ttf", 64)
    d.text((x0, 64), "swish", font=ys, fill=VIOLET_L)
    d.text((x0 + d.textlength("swish", font=ys), 64), "line", font=ys, fill=WHITE)

    slate = model.get("slate_date") or date.today().isoformat()
    day = date.fromisoformat(slate).strftime("%A %B %-d").upper()
    d.text((x0, 182), day, font=font("DMSans-800.ttf", 30), fill=VIOLET_L)
    d.text((x0, 222), "Tonight's longest streaks", font=font("DMSans-800.ttf", 68), fill=WHITE)

    y, rh, gap = 340, 150, 18
    for t in rows:
        d.rounded_rectangle((x0 - 16, y, W - x0 + 16, y + rh), radius=28, fill=CARD, outline=LINE, width=2)
        tc = hex_rgb(color(t["team"]))
        cx, cy, r = x0 + 50, y + rh // 2, 44
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=tc)
        num = str(t.get("num") or "").strip()[:3] or "".join(w[0] for w in t["name"].split()[:2]).upper()
        nf = font("DMSans-800.ttf", 38 if len(num) < 3 else 30)
        d.text((cx, cy + 2), num, font=nf, fill=(14, 14, 20) if light(tc) else WHITE, anchor="mm")

        tx, right = cx + r + 26, W - x0 - 190
        d.text((tx, y + 30), t["name"], font=fit(d, t["name"], "DMSans-700.ttf", 42, right - tx), fill=WHITE)
        mark = f"{t['line']}+ {t['label']}" if t["market"] not in ("dd", "td") else t["label"]
        sub = f"{t['team']} {'vs' if t['home'] else '@'} {t['opp']}  ·  {mark}"
        d.text((tx, y + 88), sub, font=fit(d, sub, "DMSans-700.ttf", 27, right - tx), fill=MUTED)

        sx = W - x0 - 10
        d.text((sx, y + 22), str(t["streak"]), font=font("DMSans-800.ttf", 72), fill=VIOLET_L, anchor="ra")
        d.text((sx, y + 104), "IN A ROW", font=font("DMSans-800.ttf", 22), fill=MUTED, anchor="ra")
        y += rh + gap

    d.text((x0, H - 150), "Every player's hit rates, free:", font=font("DMSans-700.ttf", 32), fill=MUTED)
    d.text((x0, H - 106), "swishline.app", font=font("DMSans-800.ttf", 52), fill=WHITE)
    d.text((W - x0, H - 92), "Stats, not tips · 18+/21+", font=font("DMSans-500.ttf", 24), fill=MUTED, anchor="ra")

    out_dir.mkdir(parents=True, exist_ok=True)
    img.save(out_dir / "streaks.png")
    img.save(out_dir / f"{slate}-streaks.png")
    for old in sorted(out_dir.glob("20*-streaks.png"))[:-14]:   # keep two weeks
        old.unlink()
    return out_dir / "streaks.png"
