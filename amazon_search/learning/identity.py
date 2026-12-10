"""Conservative product and review identity helpers.

Predictions are suggestions. They never delete source rows or merge variants.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata


PRODUCT_ROLES = {"main_product", "accessory", "spare_part", "bundle", "unclear"}

_ROLE_CUES = {
    "bundle": (
        r"\b(bundle|combo|multipack|pack of (?:[2-9]|\d{2,})|set of (?:[2-9]|\d{2,})|kit completo|kit da [2-9]\d*|confezione da [2-9]\d*)\b",
    ),
    "spare_part": (
        r"\b(replacement|spare part|ricambio|pezzo di ricambio|refill|cartuccia di ricambio)\b",
    ),
    "accessory": (
        r"\b(accessory|accessories|accessorio|accessori|case|cover|custodia|mount|supporto|cavo|cable|adapter|adattatore|filter|filtro|strap|cinturino|federa|pillowcase|copricuscino|pillow cover|inserto|insert)\b",
    ),
    "main_product": (
        r"\b(dash ?cam|power ?bank|usb[- ]?c charger|caricatore usb|lampada|light therapy|aspirator|aspirapolvere|camera|smartwatch|headphones|cuffie|cuscino|cuscinetto|guanciale|pillow|cushion)\b",
    ),
}


def normalize_text(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def stable_hash(value: object) -> str:
    return hashlib.sha256(normalize_text(value).encode("utf-8")).hexdigest()


def hash_reviewer(value: object) -> str | None:
    """Pseudonymize source reviewer ID before local persistence; never export it."""
    value = str(value or "").strip()
    return hashlib.sha256(value.encode("utf-8")).hexdigest() if value else None


def classify_product_role(title: str, description: str = "", *, extra_cues: dict | None = None) -> dict:
    """Return open-world lexical proposal with evidence and explicit review state.

    A bare title is insufficient to certify a role. Conflicting and weak signals
    remain `unclear`; callers may add local-model or human labels later.
    """
    # Listing titles carry item identity; boilerplate in descriptions often says
    # "pack of 1" or mentions another product and must not flip the role.
    text = normalize_text(title) or normalize_text(description)
    cues = dict(_ROLE_CUES)
    for role, patterns in (extra_cues or {}).items():
        if role not in PRODUCT_ROLES - {"unclear"}:
            continue
        cues[role] = tuple(cues.get(role, ())) + tuple(patterns)
    found = {role: [p for p in patterns if re.search(p, text)]
             for role, patterns in cues.items()}
    found = {role: hits for role, hits in found.items() if hits}
    if re.search(r"\b(tappetino|mat|pad|insert|inserto)\b.{0,50}\b(cuscino|pillow|guanciale)\b", text):
        found.setdefault("accessory", []).append("cooling_insert_for_pillow")
    # Explicit pack/kit wording describes buyer's bundle even when components are
    # accessories; the component taxonomy remains in separate claims/metadata.
    if "bundle" in found:
        role = "bundle"
    else:
        title_text = normalize_text(title)
        if "spare_part" in found:
            role = "spare_part"
        elif "accessory" in found and (
            "main_product" not in found
            or re.search(r"\b(case|cover|custodia|mount|supporto|cavo|cable|adapter|adattatore|filter|filtro|federa|pillowcase|copricuscino|inserto|insert|tappetino|pad)\s+(for|per|di)\b", title_text)
            or "cooling_insert_for_pillow" in found.get("accessory", [])
            or re.match(r"\s*(case|cover|custodia|mount|supporto|cavo|cable|adapter|adattatore|filter|filtro|federa|pillowcase|copricuscino)\b", title_text)
        ):
            role = "accessory"
        elif "main_product" in found:
            role = "main_product"
        elif "accessory" in found:
            role = "accessory"
        else:
            role = "unclear"
    confidence = {"unclear": 0.0, "main_product": 0.55, "accessory": 0.75,
                  "spare_part": 0.8, "bundle": 0.75}[role]
    return {"role": role, "confidence": confidence, "status": "suggested_needs_review",
            "matched_signals": sorted(found), "cue_patterns": found}


def compare_product_identity(a: dict, b: dict) -> dict:
    """Compare records without treating parent-ASIN family as same variant."""
    asin_a, asin_b = str(a.get("asin") or "").upper(), str(b.get("asin") or "").upper()
    parent_a = str(a.get("parent_asin") or "").upper()
    parent_b = str(b.get("parent_asin") or "").upper()
    if asin_a and asin_a == asin_b:
        return {"relation": "same_asin_record", "merge": True, "confidence": 1.0,
                "reason": "exact ASIN; source snapshots remain separate"}
    if parent_a and parent_a == parent_b:
        return {"relation": "same_parent_family", "merge": False, "confidence": 1.0,
                "reason": "parent ASIN groups a family; child variants may differ"}
    model_a, model_b = normalize_text(a.get("model")), normalize_text(b.get("model"))
    specs_a, specs_b = a.get("specs") or {}, b.get("specs") or {}
    if model_a and model_a == model_b and specs_a and specs_b:
        shared = set(specs_a) & set(specs_b)
        same = [k for k in shared if normalize_text(specs_a[k]) == normalize_text(specs_b[k])]
        conflict = [k for k in shared if normalize_text(specs_a[k]) != normalize_text(specs_b[k])]
        if conflict:
            return {"relation": "model_match_specs_conflict", "merge": False, "confidence": 0.0,
                    "reason": "same model string but conflicting specs", "conflict_fields": sorted(conflict)}
        if same:
            return {"relation": "possible_same_variant", "merge": False, "confidence": 0.65,
                    "reason": "model and some specs match; independent confirmation required",
                    "matched_fields": sorted(same)}
    return {"relation": "unresolved_or_distinct", "merge": False, "confidence": 0.0,
            "reason": "insufficient exact identity evidence"}


def review_duplicate_status(a: dict, b: dict) -> str:
    """Classify a pair, never discard either review.

    Different reviewers, ASINs, or dates stay independent. Missing reviewer IDs
    make identical prose only a possible template/copy, never a dedupe decision.
    """
    if a.get("source_row_id") and a.get("source_row_id") == b.get("source_row_id"):
        return "same_source_row"
    text_a, text_b = normalize_text(a.get("text")), normalize_text(b.get("text"))
    if not text_a or text_a != text_b:
        return "independent"
    if str(a.get("asin") or "") != str(b.get("asin") or ""):
        return "independent"
    user_a, user_b = a.get("reviewer_hash") or hash_reviewer(a.get("user_id")), b.get("reviewer_hash") or hash_reviewer(b.get("user_id"))
    if not user_a or not user_b:
        return "possible_duplicate_reviewer_unknown"
    if user_a != user_b:
        return "independent"
    date_a, date_b = str(a.get("review_date") or ""), str(b.get("review_date") or "")
    return "same_reviewer_exact_text_same_date" if date_a == date_b else "same_reviewer_repeated_text"
