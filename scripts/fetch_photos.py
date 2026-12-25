"""Find a free-licensed photo for each current player and keep a small copy on swishline.

Runs on GitHub Actions (the photos workflow), never during the normal data build.
For each player in data/p it:
  1. searches English Wikipedia for the player's page (title must contain his surname, description must mention basketball),
  2. takes that page's lead image (Wikipedia only uses free images as lead images),
  3. reads the file's licence and author on Wikimedia Commons and keeps it only if the licence is
     CC0, public domain, CC BY or CC BY-SA,
  4. saves a 256x256 WebP crop to assets/ph/<slug>.webp and the credit to data/photos.json.
Visitors' browsers load the copy from swishline.app, so nothing is requested from Wikimedia when someone visits.
Players listed in data/photos_block.json (wrong person, old team, bad shot ...) are skipped and their files removed
(entries with "crop": "top" are kept but cropped from the top instead of around the detected face).
The site only shows photos listed in data/photos_ok.json: every photo is checked by eye before it goes live.
Usage: python scripts/fetch_photos.py [--all]   (--all re-checks players already done)
"""
import html
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import numpy as np
from PIL import Image

import cv2


def _cascade():
    """OpenCV's bundled frontal-face model (its folder moved between OpenCV versions)."""
    names = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "haarcascade_frontalface_default.xml")]  # copy kept in the repo
    if getattr(cv2, "data", None) is not None:
        names.append(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
    base = os.path.dirname(cv2.__file__)
    for dirpath, _, files in os.walk(base):
        if "haarcascade_frontalface_default.xml" in files:
            names.append(os.path.join(dirpath, "haarcascade_frontalface_default.xml"))
    for n in names:
        c = cv2.CascadeClassifier(n)
        if not c.empty():
            print("face model:", n)
            return c
    raise SystemExit("OpenCV face model not found: refusing to crop without face detection")


FACES = _cascade()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "assets", "ph")
DB = os.path.join(ROOT, "data", "photos.json")
BLOCK = os.path.join(ROOT, "data", "photos_block.json")
UA = "swishline-bot/1.0 (https://www.swishline.app; swishlineapp@gmail.com)"
OK_LICENCE = re.compile(r"^(CC0( 1\.0)?|Public domain|PD|CC BY(-SA)? ?\d\.\d( [a-z]{2})?)$", re.I)


def get(url, params=None, raw=False):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            return data if raw else json.loads(data)
        except Exception as e:  # network hiccup or rate limit: wait and retry
            if attempt == 3:
                print("  failed:", url[:120], e)
                return None
            time.sleep(2 + 3 * attempt)


def norm(s):
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def surname(name):
    n = re.sub(r",? (jr|sr|ii|iii|iv)\.?$", "", norm(name).strip())
    return re.sub(r"[^a-z]", "", n.split(" ")[-1])


def strip_html(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def find_page(name):
    """English Wikipedia page of this basketball player, with its lead image file name."""
    for query in (f"{name} basketball player", f"{name} basketball"):
        d = get("https://en.wikipedia.org/w/api.php", {
            "action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": 3,
            "prop": "pageimages|description", "piprop": "name"})
        pages = sorted(((d or {}).get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 9))
        for p in pages:
            title_ok = surname(name) in re.sub(r"[^a-z]", "", norm(p.get("title", "")))
            desc_ok = "basketball" in (p.get("description") or "").lower()
            if title_ok and desc_ok:
                return p.get("title"), p.get("pageimage")
        time.sleep(0.3)
    return None, None


def file_info(fname):
    d = get("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "titles": "File:" + fname, "prop": "imageinfo",
        "iiprop": "url|extmetadata|size", "iiurlwidth": 1400})
    pages = ((d or {}).get("query") or {}).get("pages", {})
    for p in pages.values():
        ii = (p.get("imageinfo") or [None])[0]
        if ii:
            return ii
    return None


def face_crop(img):
    """Square crop around the biggest clear face (head and shoulders). None if there is no clear face,
    or if the face is so small that the crop would be blurry."""
    w, h = img.size
    gray = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2GRAY)
    faces = FACES.detectMultiScale(gray, scaleFactor=1.08, minNeighbors=7, minSize=(max(40, w // 25),) * 2)
    if len(faces) == 0:
        return None
    fx, fy, fw, fh = max(faces, key=lambda f: f[2] * f[3])
    side = min(int(fw * 2.6), w, h)
    if side < 170:                       # the face is tiny in the photo: the crop would be blurry
        return None
    cx, cy = fx + fw / 2, fy + fh * 0.7  # a little below the face centre, so the chin and shoulders show
    left = int(min(max(cx - side / 2, 0), w - side))
    top = int(min(max(cy - side / 2, 0), h - side))
    return img.crop((left, top, left + side, top + side))


def square_crop(img):
    """Square crop biased to the top of the photo, where the face usually is."""
    w, h = img.size
    if h > w:
        top = min(h - w, round(h * 0.04))
        return img.crop((0, top, w, top + w))
    left = (w - h) // 2
    return img.crop((left, 0, left + h, h))


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    db = json.load(open(DB)) if os.path.exists(DB) else {}
    block = json.load(open(BLOCK)) if os.path.exists(BLOCK) else {}
    redo = "--all" in sys.argv
    players = []
    for f in sorted(os.listdir(os.path.join(ROOT, "data", "p"))):
        if f.endswith(".json"):
            p = json.load(open(os.path.join(ROOT, "data", "p", f)))
            if any(r[3] > 0 for r in p.get("log", [])):
                players.append((f[:-5], p["n"]))
    found = 0
    for slug, name in players:
        path = os.path.join(OUT_DIR, slug + ".webp")
        if (block.get(slug) or {}).get("manual"):   # photo picked by hand (photo_candidates.py --promote): leave it alone
            continue
        top_only = (block.get(slug) or {}).get("crop") == "top"   # reviewed: the face detector misses, a top crop is fine
        if slug in block and not top_only:
            db.pop(slug, None)
            if os.path.exists(path):
                os.remove(path)
            continue
        crop_changed = top_only != (db.get(slug, {}).get("crop") == "top")
        if slug in db and not redo and not crop_changed and (db[slug].get("file") is None or os.path.exists(path)):
            continue
        title, fname = find_page(name)
        rec = {"name": name, "checked": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "file": None}
        if fname:
            ii = file_info(fname)
            meta = (ii or {}).get("extmetadata", {})
            lic = strip_html(meta.get("LicenseShortName", {}).get("value"))
            if ii and OK_LICENCE.match(lic):
                data = get(ii.get("thumburl") or ii["url"], raw=True)
                img = Image.open(io.BytesIO(data)).convert("RGB") if data else None
                crop = (square_crop(img) if top_only else face_crop(img)) if img else None
                if crop is None:
                    rec["skipped"] = "no clear face" if img else "download failed"
                    if os.path.exists(path):
                        os.remove(path)
                else:
                    crop.resize((256, 256), Image.LANCZOS).save(path, "WEBP", quality=82, method=6)
                    rec.update({
                        "file": fname, "page": title,
                        "src": ii.get("descriptionurl") or "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(fname),
                        "author": strip_html(meta.get("Artist", {}).get("value"))[:80] or "Unknown author",
                        "licence": lic, "licence_url": strip_html(meta.get("LicenseUrl", {}).get("value")),
                        "taken": strip_html(meta.get("DateTimeOriginal", {}).get("value"))[:10],
                    })
                    if top_only:
                        rec["crop"] = "top"
                    found += 1
            else:
                rec["skipped"] = f"licence '{lic}'" if ii else "no file info"
        db[slug] = rec
        print(f"{name:32} {'OK  ' + rec['licence'] if rec.get('file') else '--  ' + rec.get('skipped', 'no page photo')}")
        time.sleep(0.25)
        json.dump(db, open(DB, "w"), indent=1, ensure_ascii=False, sort_keys=True)
    # remove photos of players who are no longer in the data
    live = {s for s, _ in players}
    for slug in list(db):
        if slug not in live:
            db.pop(slug)
            if os.path.exists(os.path.join(OUT_DIR, slug + ".webp")):
                os.remove(os.path.join(OUT_DIR, slug + ".webp"))
    json.dump(db, open(DB, "w"), indent=1, ensure_ascii=False, sort_keys=True)
    have = sum(1 for r in db.values() if r.get("file"))
    print(f"\nnew photos this run: {found}; players with a photo: {have} of {len(players)}")


if __name__ == "__main__":
    main()
