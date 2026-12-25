"""Second pass for players without an approved photo: search Wikimedia Commons directly.

For each current player not in data/photos_ok.json, search Commons files for his name (file title must contain
his surname, and the file must be in a category or description that mentions basketball), keep up to 3 files with a
free licence (same rules as fetch_photos.py) and a clear face, and save face crops as review candidates:
  review/ph/<slug>-<n>.webp  +  review/photo_candidates.json (credit for each).
Nothing here goes on the site. After a candidate is checked by eye, promote it with:
  python scripts/photo_candidates.py --promote <slug>-<n> [<slug>-<n> ...]
which copies it to assets/ph/<slug>.webp, writes its credit to data/photos.json and adds the player to data/photos_ok.json.
"""
import io
import json
import os
import re
import shutil
import sys
import time

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_photos as fp  # noqa: E402  (same licence rules, face crop, HTTP helper)

ROOT = fp.ROOT
CAND_DIR = os.path.join(ROOT, "review", "ph")
CAND_DB = os.path.join(ROOT, "review", "photo_candidates.json")


def search_files(name):
    d = fp.get("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "list": "search", "srnamespace": 6, "srlimit": 15,
        "srsearch": f'"{name}" basketball'})
    hits = ((d or {}).get("query") or {}).get("search", [])
    sur = fp.surname(name)
    out = []
    for h in hits:
        title = h["title"]                       # "File:....jpg"
        if not re.search(r"\.(jpe?g|png|webp)$", title, re.I):
            continue
        if sur not in re.sub(r"[^a-z]", "", fp.norm(title)):
            continue
        out.append(title[len("File:"):])
    return out


def find_candidates():
    os.makedirs(CAND_DIR, exist_ok=True)
    ok = set(json.load(open(os.path.join(ROOT, "data", "photos_ok.json"))))
    cands = json.load(open(CAND_DB)) if os.path.exists(CAND_DB) else {}
    players = []
    for f in sorted(os.listdir(os.path.join(ROOT, "data", "p"))):
        if f.endswith(".json"):
            p = json.load(open(os.path.join(ROOT, "data", "p", f)))
            if f[:-5] not in ok and any(r[3] > 0 for r in p.get("log", [])):
                players.append((f[:-5], p["n"]))
    current = fp.json.load(open(fp.DB)) if os.path.exists(fp.DB) else {}
    for slug, name in players:
        if slug in cands:
            continue
        files = search_files(name)
        already = (current.get(slug) or {}).get("file")
        kept = []
        for fname in files:
            if fname == already or len(kept) >= 3:
                continue                         # the Wikipedia photo was already reviewed and rejected
            ii = fp.file_info(fname)
            meta = (ii or {}).get("extmetadata", {})
            lic = fp.strip_html(meta.get("LicenseShortName", {}).get("value"))
            if not ii or not fp.OK_LICENCE.match(lic):
                continue
            data = fp.get(ii.get("thumburl") or ii["url"], raw=True)
            if not data:
                continue
            crop = fp.face_crop(Image.open(io.BytesIO(data)).convert("RGB"))
            if crop is None:
                continue
            key = f"{slug}-{len(kept) + 1}"
            crop.resize((256, 256), Image.LANCZOS).save(os.path.join(CAND_DIR, key + ".webp"), "WEBP", quality=82, method=6)
            kept.append({"key": key, "file": fname, "src": ii.get("descriptionurl"),
                         "author": fp.strip_html(meta.get("Artist", {}).get("value"))[:80] or "Unknown author",
                         "licence": lic, "licence_url": fp.strip_html(meta.get("LicenseUrl", {}).get("value")),
                         "taken": fp.strip_html(meta.get("DateTimeOriginal", {}).get("value"))[:10]})
            time.sleep(0.2)
        cands[slug] = {"name": name, "candidates": kept}
        print(f"{name:32} {len(kept)} candidate(s)")
        json.dump(cands, open(CAND_DB, "w"), indent=1, ensure_ascii=False, sort_keys=True)
        time.sleep(0.3)
    n = sum(len(c["candidates"]) for c in cands.values())
    print(f"\n{n} candidates for {sum(1 for c in cands.values() if c['candidates'])} of {len(players)} players")


def promote(keys):
    cands = json.load(open(CAND_DB))
    db = json.load(open(fp.DB))
    ok_path = os.path.join(ROOT, "data", "photos_ok.json")
    ok = json.load(open(ok_path))
    block_path = fp.BLOCK
    block = json.load(open(block_path)) if os.path.exists(block_path) else {}
    for key in keys:
        slug, n = key.rsplit("-", 1)
        c = next(x for x in cands[slug]["candidates"] if x["key"] == key)
        shutil.copy(os.path.join(CAND_DIR, key + ".webp"), os.path.join(ROOT, "assets", "ph", slug + ".webp"))
        db[slug] = {"name": cands[slug]["name"], "checked": time.strftime("%Y-%m-%d"), "file": c["file"], "page": None,
                    "src": c["src"], "author": c["author"], "licence": c["licence"], "licence_url": c["licence_url"],
                    "taken": c["taken"], "manual": True}
        block[slug] = {"name": cands[slug]["name"], "why": "photo chosen by hand from Commons search", "manual": True}
        if slug not in ok:
            ok.append(slug)
        print("promoted", key)
    json.dump(db, open(fp.DB, "w"), indent=1, ensure_ascii=False, sort_keys=True)
    json.dump(sorted(ok), open(ok_path, "w"), indent=0)
    json.dump(dict(sorted(block.items())), open(block_path, "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    if "--promote" in sys.argv:
        promote(sys.argv[sys.argv.index("--promote") + 1:])
    else:
        find_candidates()
