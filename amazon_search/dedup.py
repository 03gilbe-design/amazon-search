# -*- coding: utf-8 -*-
"""Rebrand/same-mold detection via perceptual image hashing.

Products get relisted under different brands/titles with the *same* stock
photo (identical or resized) at different prices. Text/title similarity
misses this entirely; the product photo doesn't lie. Group by pHash
(Hamming distance <= threshold) to surface these families and their price
spread, so "same mold, pick the cheapest" becomes a checkable fact instead
of a guess.

Needs the `imagehash` package (pip install imagehash). Requires local image
files (see imagecache.py to fetch them first).
"""
from __future__ import annotations
from pathlib import Path


def phash_families(images: dict[str, str], *, threshold: int = 8) -> list[dict]:
    """Group items whose product photo is near-identical.

    Handles mirrored listings — a horizontally-flipped product shot has a plain pHash
    distance of ~30 from the original (measured), way above any sane threshold, so a
    naive single-hash compare misses it entirely. Each image gets hashed BOTH as-is and
    mirrored; two images match if the best (minimum) distance across those combinations
    clears the threshold — mirrored duplicates that would otherwise be invisible now
    match at distance ~0-8 like a normal duplicate.

    images: {item_id: local_image_path}. Returns a list of families, each
    `{"items": [item_id, ...], "diff_image": bool, "min_distance": int}` — diff_image is
    True when the family was found despite the source images not being byte-identical
    (resized/re-encoded/cropped copies of the same shot, not just literal dupes).
    `min_distance` is the closest pairwise Hamming distance found inside the family (0 =
    byte-identical hash, higher = more different but still under threshold) — sort
    families by this to put the most-confident matches first. Singletons (no match) are
    omitted.
    """
    import imagehash
    from PIL import Image, ImageOps

    def _trim_white(im: "Image.Image", thresh: int = 240) -> "Image.Image":
        """Croppa la cornice bianca prima dell'hash. Foto Amazon = prodotto su bianco;
        lo stesso prodotto RIMESSO dentro una foto più grande (inset/angolo) misurava
        dist 32-40 (invisibile) — dopo il trim torna a 0. Costo: un getbbox, ~ms."""
        try:
            mask = im.convert("L").point(lambda p: 255 if p < thresh else 0)
            box = mask.getbbox()
            return im.crop(box) if box else im
        except Exception:
            return im

    # Misure reali (foto prodotto, soglia 8): resize=0, mirror=0 (con hash specchiato),
    # rot 3°=2, inset/angolo=0 (dopo trim) — coperti. Rot 90/180/270 hashate a parte.
    # Crop parziale resta fuori (dist ~24): lo copre il fingerprint numerico del titolo.
    variants: dict[str, list["imagehash.ImageHash"]] = {}
    hashes: dict[str, "imagehash.ImageHash"] = {}
    for item_id, path in images.items():
        try:
            im = _trim_white(Image.open(path).convert("RGB"))
            hashes[item_id] = imagehash.phash(im)
            variants[item_id] = [
                hashes[item_id],
                imagehash.phash(ImageOps.mirror(im)),
                imagehash.phash(im.rotate(90, expand=True)),
                imagehash.phash(im.rotate(180)),
                imagehash.phash(im.rotate(270, expand=True)),
            ]
        except Exception:
            continue

    def _best_distance(a: str, b: str) -> int:
        # tutte le varianti di A contro B com'è: copre ogni trasformazione relativa
        return min(v - hashes[b] for v in variants[a])

    ids = list(hashes)
    seen: set[str] = set()
    families: list[dict] = []
    for i, a in enumerate(ids):
        if a in seen:
            continue
        group = [a]
        group_min_dist = 999
        seen.add(a)
        for b in ids[i + 1:]:
            if b in seen:
                continue
            d = _best_distance(a, b)
            if d <= threshold:
                group.append(b)
                seen.add(b)
                group_min_dist = min(group_min_dist, d)
        if len(group) > 1:
            paths = {images[x] for x in group}
            families.append({"items": group, "diff_image": len(paths) > 1,
                              "min_distance": group_min_dist})
    families.sort(key=lambda f: f["min_distance"])
    return families


def price_spread(family_items: list[str], prices: dict[str, float]) -> float | None:
    """Max-min price within a family, ignoring items with no known price."""
    vals = [prices[i] for i in family_items if prices.get(i) is not None]
    if len(vals) < 2:
        return None
    return max(vals) - min(vals)


# --- numeric spec fingerprint: rebrand detection when the photo is DIFFERENT ---
# pHash only catches relistings that reuse the same stock photo. Rebrands that shot
# their own photo are invisible to it — but same-mold products quote the same exact
# measurements in the title ("20.3x7.6 cm", "150kg", "72dB"). Numbers with units are
# hard to fake accidentally: two listings sharing several of them are the same mold.

import re as _re

_NUM_UNIT_RX = _re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(x\s*\d+(?:[.,]\d+)?(?:\s*x\s*\d+(?:[.,]\d+)?)?)?\s*"
    r"(cm|mm|m|kg|g|gb|w|watt|db|v|volt|ah|mah|hz|khz|ore|lm|ohm|Ω|pollici|inch|\"|'')(?![a-zà-ù])",
    _re.IGNORECASE)


def numeric_fingerprint(title: str) -> frozenset[str]:
    """Normalized number+unit tokens from a title. '20,3 cm' and '20.3cm' -> same token.
    Dimension chains (20x30x5 cm) are kept whole — they're the most identifying."""
    toks = set()
    for m in _NUM_UNIT_RX.finditer(title or ""):
        num, dims, unit = m.group(1), m.group(2) or "", m.group(3)
        tok = (num + dims).replace(",", ".").replace(" ", "").lower()
        unit = {"watt": "w", "volt": "v", "ω": "ohm", "''": '"', "pollici": "inch"}.get(unit.lower(), unit.lower())
        toks.add(f"{tok}{unit}")
    return frozenset(toks)


def spec_families(titles: dict[str, str], *, min_shared: int = 2,
                  max_pool_ratio: float = 0.5) -> list[dict]:
    """Group items whose titles share >= min_shared rare numeric tokens.

    titles: {item_id: title}. Tokens present in more than max_pool_ratio of the pool
    are generic for the query ("12v" on a car-audio search) and are ignored — only
    discriminative numbers count. Returns [{"items": [...], "shared": [tokens]}],
    singletons omitted. Greedy like phash_families; meant as a complementary,
    lower-confidence tier (match="specs") after the photo-based one.
    """
    fps = {i: numeric_fingerprint(t) for i, t in titles.items()}
    n = len(fps)
    if n < 2:
        return []
    # drop tokens too common in this pool to identify anything
    counts: dict[str, int] = {}
    for fp in fps.values():
        for t in fp:
            counts[t] = counts.get(t, 0) + 1
    cutoff = max(2, int(n * max_pool_ratio))
    fps = {i: frozenset(t for t in fp if counts[t] <= cutoff) for i, fp in fps.items()}

    ids = list(fps)
    seen: set[str] = set()
    families: list[dict] = []
    for i, a in enumerate(ids):
        if a in seen:
            continue
        group, shared = [a], set()
        for b in ids[i + 1:]:
            if b in seen:
                continue
            common = fps[a] & fps[b]
            if len(common) >= min_shared:
                group.append(b)
                seen.add(b)
                shared |= common
        if len(group) > 1:
            seen.add(a)
            families.append({"items": group, "shared": sorted(shared)})
    families.sort(key=lambda f: -len(f["shared"]))
    return families


# --- prodotto DENTRO un'altra foto (scene compositing) ---
# Caso reale (test utente, collari neri): stesso prodotto rifotografato in una scena
# con 3 copie + persona. pHash globale = cieco (nessun match a soglia 16), template
# matching grayscale/edge non separa (prodotti scuri simili). SIFT + RANSAC sì:
# misurato inliers veri {13,20,44} vs falsi ≤7 → soglia 10. Costo ~1s/coppia,
# quindi opt-in e limitato a coppie candidate, mai sul prodotto cartesiano.

def _sift_extract(path: str, size: int = 500):
    """Estrae coordinate keypoints (Nx2 float32) e descrittori SIFT una sola volta per immagine.
    Usa np.fromfile + imdecode per supportare path Windows con spazi o caratteri Unicode."""
    import cv2
    import numpy as np

    buf = np.fromfile(path, dtype=np.uint8)
    im = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if im is None or not im.size:
        return None, None
    sh = size / max(im.shape[:2])
    gray = cv2.cvtColor(cv2.resize(im, None, fx=sh, fy=sh), cv2.COLOR_BGR2GRAY)
    kps, desc = cv2.SIFT_create(400).detectAndCompute(gray, None)
    if desc is None or not kps or len(kps) < 4:
        return None, None
    pts = np.float32([kp.pt for kp in kps])
    return pts, desc


def _sift_inliers(pts1, d1, pts2, d2, *, min_span_px: float = 45.0) -> int:
    """RANSAC geometric inliers tra due set pre-calcolati di feature SIFT.
    Backstop geometrico: scarta omografie degeneri o confinate a un minuscolo bollino
    ('4K', 'WiFi', 'GPS' negli angoli delle infografiche Amazon) richiedendo che gli
    inliers coprano un'area reale del corpo prodotto (>= min_span_px su entrambi gli assi)."""
    import cv2
    import numpy as np

    if d1 is None or d2 is None or len(pts1) < 4 or len(pts2) < 4:
        return 0
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(d1, d2, k=2)
    good = [m for p in pairs if len(p) == 2 for m, n in (p,) if m.distance < 0.72 * n.distance]
    if len(good) < 8:
        return 0
    src = pts1[[m.queryIdx for m in good]]
    dst = pts2[[m.trainIdx for m in good]]
    H, mask = cv2.findHomography(src.reshape(-1, 1, 2), dst.reshape(-1, 1, 2), cv2.RANSAC, 4.5)
    if H is None or mask is None:
        return 0
    inlier_mask = mask.ravel().astype(bool)
    n_in = int(inlier_mask.sum())
    if n_in < 8:
        return 0
    in_src = src[inlier_mask]
    in_dst = dst[inlier_mask]
    # Reject degenerate point collapses or tiny corner-badge matches ("4K" / "STARVIS 2" stickers)
    if (np.ptp(in_src[:, 0]) < min_span_px or np.ptp(in_src[:, 1]) < min_span_px or
            np.ptp(in_dst[:, 0]) < min_span_px or np.ptp(in_dst[:, 1]) < min_span_px):
        return 0
    det = abs(float(H[0, 0] * H[1, 1] - H[0, 1] * H[1, 0]))
    if not (0.05 <= det <= 20.0):
        return 0
    return n_in


def image_in_scene(template_path: str, scene_path: str, *, size: int = 500) -> int:
    """Quanti feature-match geometricamente coerenti (RANSAC inliers) del prodotto
    `template` si trovano dentro `scene`. >= 10 = il prodotto è in quella foto.
    0 se opencv non è installato o le immagini non si leggono."""
    try:
        import cv2  # noqa: F401
    except ImportError:
        return 0
    try:
        pts1, d1 = _sift_extract(template_path, size)
        pts2, d2 = _sift_extract(scene_path, size)
        return _sift_inliers(pts1, d1, pts2, d2)
    except Exception:
        return 0


def scene_families(images: dict[str, str], *, threshold: int = 10,
                   max_pairs: int = 2500, size: int = 500) -> list[dict]:
    """Famiglie 'stesso prodotto rifotografato/fotomontato in scene diverse' (SIFT + RANSAC).

    Ottimizzazione O(N) + multithread C++ (OpenCV rilascia il GIL):
      1. Calcola SIFT 1 sola volta per immagine in parallelo (~0.15s per 30 foto).
      2. Confronta le coppie con BFMatcher + RANSAC in parallelo (~0.4s per 500+ coppie).
    """
    try:
        import cv2  # noqa: F401
    except ImportError:
        return []
    if len(images) < 2:
        return []

    from concurrent.futures import ThreadPoolExecutor

    ids = list(images)

    def _safe_extract(item_id: str):
        try:
            return item_id, _sift_extract(images[item_id], size)
        except Exception:
            return item_id, (None, None)

    feats: dict[str, tuple] = {}
    with ThreadPoolExecutor(max_workers=min(8, len(ids))) as ex:
        for item_id, (pts, desc) in ex.map(_safe_extract, ids):
            if desc is not None:
                feats[item_id] = (pts, desc)

    valid_ids = [i for i in ids if i in feats]
    if len(valid_ids) < 2:
        return []

    cand_pairs: list[tuple[str, str]] = []
    for ix, a in enumerate(valid_ids):
        for b in valid_ids[ix + 1:]:
            cand_pairs.append((a, b))
            if len(cand_pairs) >= max_pairs:
                break
        if len(cand_pairs) >= max_pairs:
            break

    def _match_pair(pair: tuple[str, str]) -> tuple[str, str, int]:
        a, b = pair
        p1, d1 = feats[a]
        p2, d2 = feats[b]
        try:
            s = max(_sift_inliers(p1, d1, p2, d2), _sift_inliers(p2, d2, p1, d1))
            return a, b, s
        except Exception:
            return a, b, 0

    # Direct-anchor grouping (no transitive chaining across unrelated shared corner icons)
    adj: dict[str, set[str]] = {i: set() for i in valid_ids}
    with ThreadPoolExecutor(max_workers=min(8, len(cand_pairs))) as ex:
        for a, b, score in ex.map(_match_pair, cand_pairs):
            if score >= threshold:
                adj[a].add(b)
                adj[b].add(a)

    seen: set[str] = set()
    families: list[dict] = []
    for a in valid_ids:
        if a in seen:
            continue
        group = [a] + [b for b in valid_ids if b != a and b not in seen and b in adj[a]]
        if len(group) > 1:
            seen.update(group)
            families.append({"items": group, "match": "scene"})
    return families


# --- pseudo-brand signal (idea da AmazonBrandFilter, ★54: filtrare per brand noti) ---
# I rebrand cinesi usano nomi generati per il registro marchi USA: consonanti a caso,
# tutto maiuscolo ("XKJIYU", "BZDZMQM"). Un nome così + stesso stampo = rebrand quasi certo.

_VOWELS = set("aeiou")


def pseudo_brand_score(brand: str) -> float:
    """0 = brand plausibile, 1 = quasi certamente nome-registro-marchi generato.
    Euristica pura, niente liste esterne: rapporto vocali, digrammi impronunciabili,
    tutto-maiuscolo. Da usare come segnale, mai come esclusione automatica."""
    b = (brand or "").strip()
    if not b or len(b) < 4:
        return 0.0
    letters = [c for c in b.lower() if c.isalpha()]
    if not letters:
        return 0.0
    score = 0.0
    vowel_ratio = sum(1 for c in letters if c in _VOWELS) / len(letters)
    if vowel_ratio < 0.2:
        score += 0.5
    elif vowel_ratio < 0.3:
        score += 0.25
    # lettere rare in inglese/italiano ma comunissime nei nomi generati
    rare_ratio = sum(1 for c in letters if c in "xkjqz") / len(letters)
    if rare_ratio >= 0.4:
        score += 0.4
    elif rare_ratio >= 0.25:
        score += 0.2
    # 3+ consonanti consecutive rare in parole vere (y conta da vocale)
    run = mx = 0
    for c in letters:
        run = run + 1 if c not in _VOWELS and c != "y" else 0
        mx = max(mx, run)
    if mx >= 4:
        score += 0.35
    elif mx == 3:
        score += 0.15
    if b.isupper() and len(b) >= 5:
        score += 0.15
    return min(score, 1.0)


def rebrand_confidence(shared_tokens: list[str], brands: list[str]) -> float:
    """Combina i segnali: token numerici condivisi (spec_families) + pseudo-brand.
    >= 0.7 = mostralo come 'stesso stampo, brand diversi' con fiducia alta."""
    base = min(len(shared_tokens) / 4.0, 0.7)  # 4+ token condivisi = tetto
    pseudo = max((pseudo_brand_score(b) for b in brands), default=0.0)
    return min(base + 0.3 * pseudo, 1.0)


if __name__ == "__main__":  # self-check, no deps needed
    titles = {
        "A": "BRANDX Subwoofer Auto Slim 20.3x7.6x33 cm 150W attivo",
        "B": "NoName Sub sottile per auto 20,3 x 7,6 x 33cm 150 W bass",
        "C": "JBL BassPro SL2 125W subwoofer compatto",
        "D": "Collare cervicale regolabile taglia unica",
    }
    fams = spec_families(titles)
    assert len(fams) == 1 and set(fams[0]["items"]) == {"A", "B"}, fams
    assert numeric_fingerprint("20,3 cm") == numeric_fingerprint("20.3cm")
    assert spec_families({"A": titles["A"]}) == []
    print("dedup spec_families self-check: PASS", fams)
