"""Build an offline review queue from the YouTube census and available evidence."""
import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path


LUX = re.compile(r"\b\d[\d .,]*\s*lux\b", re.I)
DISTANCE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:cm|inches|centimetres|centimeters)\b", re.I)
MEASURE = re.compile(r"lux\s*met(?:er|re)|nachgemessen|measured|misurat[oa]", re.I)
COMMERCIAL = re.compile(r"affiliate|amazon\s+associate|partnerlink|#gifted|commission|sponsored|anzeige", re.I)


WHITE_TITLE = re.compile(
    r"\b(?:daglichtlamp(?:en)?|dagsljuslamp(?:a|or)|daylight\s+lamp|light\s+therapy\s+lamps?|lampe\s+(?:de\s+)?luminoth[e\u00e9]rapie)\b",
    re.I,
)
RED_TITLE = re.compile(
    r"\bred\s*(?:&\s*blue\s*)?light\s*(?:therapy|masks?|panels?)\b", re.I
)
MASK_TITLE = re.compile(r"\b(?:led\s+)?face\s+masks?\b", re.I)
MASK_RED = re.compile(
    r"colou?red\s+lights?\s*[:\u2013\u2014-]\s*red\b"
    r"|\bred\s+(?:light|leds?)\b", re.I,
)
SKIN_TITLE = re.compile(r"face masks?|skin|acne|hair removal|epilation", re.I)


SUNRISE_TITLE = re.compile(
    r"sunrise\s+alarm|wake[- ]up\s+(?:light|alarm)|"
    r"simulateur\s+d['\u2019]aube|\blichtwecker\b|sveglia\s+luminosa", re.I
)
NATURAL_INSTEAD = re.compile(r"\btageslicht\s+statt\s+tageslichtlampe\b", re.I)
COMPARISON = re.compile(r"\b(?:vs\.?|versus|and|und|ou|contre)\b|\u2260", re.I)


OFF_TOPIC_TITLES = {
    "10": re.compile(r"\b(?:official\s+music\s+video|acapella|karaoke|cover\s+song|saxophone|KPop\s+Demon\s+Hunters)\b", re.I),
    "20": re.compile(r"\b(?:Minecraft|Nintendo|Grand\s+Theft\s+Auto|BeamNG|Free\s+Fire|Roblox|Fortnite|Geometry\s+Dash)\b", re.I),
}


RED_FORMATS = {
    "maschera_led": r"\b(?:face\s+mask|red\s*light\s+(?:therapy\s+)?mask|led\s*mask)s?\b",
    "pannello": r"\bpanels?\b",
    "sauna": r"\bsaunas?\b",
    "portatile_manuale": r"\bhand[- ]?held\b",
    "tappetino": r"\b(?:red\s*light\s+(?:therapy\s+)?mats?|mats?\s+vs\.?\s+panels?)\b",
    "fascia": r"\b(?:red\s*light|photobiomodulation|PBM)\s+(?:therapy\s+)?(?:belts?|wraps?)\b",
    "cuffia": r"\b(?:red\s*light|lasers?)\s+(?:therapy\s+)?caps?\b",
}


def red_format(title):
    """Use the title to identify explicit forms; allow comparisons to stay mixed."""
    matches = [label for label, pattern in RED_FORMATS.items() if re.search(pattern, title, re.I)]
    if not matches:
        return "non_specificato"
    return matches[0] if len(matches) == 1 else "formati_multipli"


def route(row, description, reviews, comments, category_id=""):
    vid = row["id"]
    if vid in reviews:
        return "revisione_umana", reviews[vid]
    evidence = json.loads(row["prove"])
    title = evidence.get("titolo", {})
    tags = set(row["categorie"].split(" | "))
    title_text = row["titolo"]
    text = title_text + "\n" + description
    if RED_TITLE.search(title_text):
        tags.add("luce_rossa")
    if WHITE_TITLE.search(title_text) and not (RED_TITLE.search(title_text) or SKIN_TITLE.search(title_text)):
        tags.add("luce_bianca")
    if NATURAL_INSTEAD.search(title_text):
        return "tema_provvisorio", "luce_naturale"
    if SUNRISE_TITLE.search(title_text):
        other_theme = RED_TITLE.search(title_text) or WHITE_TITLE.search(title_text) or (
            "luce_bianca" in title or "modello" in title or "luce_rossa" in title
        )
        if COMPARISON.search(title_text) and other_theme:
            return "verifica_tema_principale", "misto"
        return "tema_provvisorio", "sveglia_luminosa"
    if MASK_TITLE.search(title_text) and MASK_RED.search(description):
        return "tema_provvisorio", "maschera_led_multicolore_con_rosso"
    if "luce_bianca" in tags and "luce_rossa" in tags:
        topic = "misto"
    elif "luce_bianca" in tags or "modello_obiettivo" in tags:
        topic = "luce_bianca"
    elif "luce_rossa" in tags:
        topic = "luce_rossa"
    elif "circadiano" in tags:
        topic = "circadiano"
    else:
        off_topic = OFF_TOPIC_TITLES.get(category_id)
        if off_topic and off_topic.search(title_text):
            return "tema_provvisorio", "fuori_tema"
        return "campione_metadati", "tema_ambiguo"
    if topic == "luce_bianca" or topic == "misto":
        if LUX.search(text) and DISTANCE.search(text) and MEASURE.search(text):
            return "controlla_segmento_misura", topic
        if evidence.get("trascrizione"):
            return "usa_trascrizione_esistente", topic
        if "modello" in title and not description.strip():
            if comments.get(vid, {}).get("signals"):
                return "valuta_indizi_commenti", topic
            return "valuta_contesto_aggiuntivo", topic
    if topic == "misto":
        return "verifica_tema_principale", topic
    return "tema_provvisorio", topic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    for filename in ("metadata_video_web.json", "metadata_video_canali.json"):
        path = folder / filename
        if path.exists():
            metadata.update(json.loads(path.read_text(encoding="utf-8")))
    comment_file = folder / "indizi_commenti.json"
    comments = json.loads(comment_file.read_text(encoding="utf-8")) if comment_file.exists() else {}
    reviews = {}
    for filename in ("revisione_mirata.csv", "revisione_descrizioni.csv", "revisione_piste_misura.csv",
                     "revisione_trascrizioni_prioritarie.csv", "revisione_video_web.csv",
                     "audit_ambigui_multiquery.csv", "revisione_video_canali.csv",
                     "audit_luce_bianca_provvisoria.csv", "revisione_gruppi_video.csv"):
        path = folder / filename
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as source:
                for row in csv.DictReader(source):
                    label = (row.get("categoria") or row.get("revisione_titolo")
                             or row.get("tipo") or row.get("tema_rivisto"))
                    if label and label != "ancora_dubbio":
                        reviews[row["id"]] = label
    counts = Counter()
    output = folder / "coda_video.csv"
    temporary = output.with_suffix(".tmp")
    with (folder / "catalogo.csv").open(encoding="utf-8-sig", newline="") as source, temporary.open(
        "w", encoding="utf-8-sig", newline=""
    ) as target:
        writer = csv.writer(target)
        writer.writerow(["id", "url", "titolo", "passo", "tema_o_revisione", "segnale_commerciale", "formato_luce_rossa"])
        for row in csv.DictReader(source):
            snippet = metadata.get(row["id"], {}).get("snippet", {})
            description = snippet.get("description", "")
            step, topic = route(row, description, reviews, comments, snippet.get("categoryId", ""))
            counts[step] += 1
            if topic == "maschera_led_multicolore_con_rosso":
                red = "maschera_led"
            elif topic in {"luce_rossa", "misto"}:
                red = red_format(row["titolo"])
            else:
                red = ""
            writer.writerow([row["id"], row["url"], row["titolo"], step, topic,
                             bool(COMMERCIAL.search(description)), red])
    temporary.replace(output)
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
