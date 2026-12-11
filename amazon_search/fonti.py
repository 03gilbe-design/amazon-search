"""Esperienza sulle fonti dati, sotto forma di codice (11/12/2026).

- FONTI: cosa funziona e cosa e' bloccato, e con quale metodo. Il codice lo consulta
  (`fonte_ok`) invece di riprovare a mano cose gia' fallite.
- lux_a_distanza: riporta i lux dichiarati a una distanza diversa (pannello come disco).
- usato_subito: annunci usati su Subito.it per una lista di modelli.

Uso: python -m amazon_search.fonti "lumie arabica" "beurer tl 40"   -> stampa gli annunci
     python -m amazon_search.fonti --check                         -> autoverifica
"""
import json
import math
import re
import subprocess
import sys
import urllib.parse

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

# stato: "ok" | "bloccato" | "inutile". Aggiornare la data quando si riprova.
FONTI = {
    "subito_curl":        ("ok",       "2026-12-11", "curl passa; JSON in __NEXT_DATA__ (prezzo, spedizione, citta')"),
    "subito_urllib":      ("bloccato", "2026-12-11", "403 per impronta TLS: usare curl"),
    "ebay_it_curl":       ("bloccato", "2026-12-11", "403"),
    "alibaba_1688":       ("bloccato", "2026-12-11", "CAPTCHA a slider con requests, Scrapling Fetcher e StealthyFetcher, anche da Kaggle"),
    "aliexpress_stealthy": ("ok",      "2026-12-11", "StealthyFetcher carica la pagina (provato su un id rimosso: nessun dato)"),
    "yandex_curl":        ("bloccato", "2026-12-11", "captcha"),
    "bing_visual_curl":   ("inutile",  "2026-12-11", "solo didascalia, i risultati visivi richiedono JS"),
    "picimagesearch":     ("inutile",  "2026-12-11", "Yandex+Baidu: 559 risultati, 0 stesso prodotto (pHash<=10 / ORB>=25)"),
    "youtube_ytdlp_pc":   ("bloccato", "2026-12-11", "429 dopo pochi video dall'IP di casa"),
    "youtube_kaggle_yta": ("ok",       "2026-12-11", "youtube-transcript-api su kernel Kaggle CPU: 12/14 (i 2 mancanti senza sottotitoli)"),
    "schede_amazon_mah":  ("inutile",  "2026-12-11", "0 schede su 70 indicano i mAh: niente watt dalla batteria"),
    "manuali_marca":      ("ok",       "2026-12-11", "Beurer (res.cloudinary.com/beurer), Lumie: lux CON distanza dichiarata"),
    "recensioni_misure":  ("ok",       "2026-12-11", "acquirenti con wattmetro/luxmetro: 14 misure su 430 top_reviews di 70 schede; "
                                                     "piu' recensioni (anche .de/.fr/.es) = piu' misure"),
    "eprel_api":          ("bloccato", "2026-12-11", "403 senza chiave; chiave gratuita da richiedere alla UE (watt+lumen ufficiali)"),
    "notice_facile":      ("bloccato", "2026-12-11", "403 al fetch del manuale Beurer TL40"),
    "amazon_aod_curl":    ("ok",       "2026-12-11", "elenco offerte /gp/product/ajax/aodAjaxMain via curl: nuovo + USATO amazon.it, gratis"),
    "amazon_dp_curl":     ("bloccato", "2026-12-11", "pagina /dp/ via curl: 4 siti ok (44 recensioni in tutto per un ASIN), "
                                                     "CAPTCHA dopo ~5 richieste: per il batch serve API recensioni a pagamento"),
}

# Dove il codice non arriva, cosa puo' fare l'utente a mano (pochi minuti, con il suo browser e la sua sessione).
A_MANO = {
    "alibaba_1688": "Apri alibaba.com, icona fotocamera, carica la foto del prodotto Amazon; dal primo annuncio uguale copia watt/lumen/dimensioni.",
    "ebay_it_curl": "Cerca il modello su ebay.it filtrando Usato; incolla prezzo + link nel CSV.",
    "amazon_aod_curl":    ("ok",       "2026-12-11", "elenco offerte /gp/product/ajax/aodAjaxMain via curl: nuovo + USATO amazon.it, gratis"),
    "amazon_dp_curl": "Apri amazon.de/.it/dp/<ASIN>, 'tutte le recensioni', cerca W / Watt / Lux / gemessen; incolla le frasi.",
    "notice_facile": "Apri il manuale nel browser (o beurer.com > servizio > manuale d'uso) e copia lux, distanza, dimensioni.",
    "eprel_api": "Cerca marca+modello su eprel.ec.europa.eu (sito pubblico): se c'e' la scheda, copia potenza W e flusso lm.",
    "yandex_curl": "Yandex Immagini nel browser: carica la foto, guarda i risultati 'simili' di negozi.",
}


def da_fare_a_mano(fonti_usate=None):
    """Elenco delle azioni manuali per le fonti bloccate (tutte, o solo quelle passate)."""
    nomi = fonti_usate or [n for n, (stato, *_) in FONTI.items() if stato == "bloccato"]
    return [(n, A_MANO[n]) for n in nomi if n in A_MANO and not fonte_ok(n)]


# Misure fatte da acquirenti nelle recensioni: watt misurati o lux a una distanza.
_MISURA_W = re.compile(r"(\d+[.,]?\d*)\s?(?:w|watt)\b", re.I)
_MISURA_LUX = re.compile(r"(\d+[.,]?\d*)\s?(tsd|k|mila|000)?\s?lux[^.]{0,40}?(\d+)\s?cm", re.I)
_PAROLE_MISURA = re.compile(r"misur|measur|gemessen|messgerät|wattmet|luxmet|lux ?meter|powerstation|presa|steckdose|"
                            r"consum|verbrauch|in realtà|actually|tatsächlich|nicht \d+|non sono", re.I)


def misure_da_recensione(testo):
    """Ritorna [(tipo, valore, frase)] solo se la frase parla di una misura dell'acquirente.
    ponytail: regex, non NLP; la frase va comunque riletta da un umano o da un LLM."""
    out = []
    for frase in re.split(r"(?<=[.!?])\s+", testo):
        if not _PAROLE_MISURA.search(frase):
            continue
        for m in _MISURA_W.finditer(frase):
            out.append(("watt", float(m.group(1).replace(",", ".")), frase.strip()[:200]))
        for m in _MISURA_LUX.finditer(frase):
            v = float(m.group(1).replace(",", "."))
            if m.group(2) or v < 100:
                v *= 1000
            out.append((f"lux@{m.group(3)}cm", v, frase.strip()[:200]))
    return out


# Dati UFFICIALI dei modelli certificati: (lux, distanza_cm, lato1_cm, lato2_cm, fonte). Solo dati letti, mai stimati.
MODELLI = {
    "lumie arabica": (10000, 25, 38, 13, "lumie.com/products/arabica-sad-light-refurbished"),
    "beurer tl 30": (10000, 10, 15.6, 23.6, "res.cloudinary.com/beurer/.../60805_TL30G_2026-06-10_09_IM1_BEU_MDR.pdf"),
    "beurer tl 70": (10000, 10, 36.6, 33.5, "res.cloudinary.com/beurer/.../60825_TL70_2022-08-16_02_IM2_BEU_IT.pdf"),
}
SOGLIA_LUX20 = 7000  # scelta nostra, non norma medica


def classifica(annunci):
    """Annunci usati + MODELLI -> righe con lux a 20 cm ed euro per 1000 lux, migliori prima.
    Modello senza dati ufficiali: lux20 vuoto e 'non verificabile' (mai inventare)."""
    out = []
    for a in annunci:
        dati = MODELLI.get(a["modello_cercato"].lower())
        prezzo = float(re.sub(r"[^\d,.]", "", a["prezzo"]).replace(",", ".") or 0) + \
            float(re.sub(r"[^\d,.]", "", a.get("spedizione", "")).replace(",", ".") or 0)
        r = dict(a, prezzo_totale=prezzo, lux20="", euro_per_1000lux20="", verdetto="non verificabile")
        if dati:
            l20 = lux_a_distanza(dati[0], dati[1], dati[2], dati[3])
            r.update(lux20=round(l20), euro_per_1000lux20=round(prezzo / l20 * 1000, 2),
                     verdetto="sopra soglia (stima)" if l20 >= SOGLIA_LUX20 else "sotto soglia (stima)", fonte_dati=dati[4])
        out.append(r)
    return sorted(out, key=lambda r: (r["lux20"] == "", r["lux20"] != "" and r["lux20"] < SOGLIA_LUX20,
                                      r["euro_per_1000lux20"] or 1e9))


def recensioni_amazon(asin, tld="it"):
    """Testi delle recensioni mostrate sulla pagina prodotto amazon.<tld> (circa 7-14 per sito, gratis, via curl).
    Stesso ASIN su it/de/fr/es = recensioni diverse: i tedeschi misurano spesso."""
    import html as _html
    r = subprocess.run(["curl", "-sL", "-A", UA, f"https://www.amazon.{tld}/dp/{asin}"], capture_output=True, timeout=60)
    t = r.stdout.decode("utf-8", "ignore")
    if re.search(r"validateCaptcha|Robot Check", t):
        raise RuntimeError(f"captcha amazon.{tld}")
    out = []
    for b in t.split('data-hook="review"')[1:]:
        m = re.search(r'data-hook="reviewText"[^>]*>(.*?)</div>', b[:20000], re.S)
        if m:
            out.append(re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip())
    return out


def offerte_amazon(asin, tld="it"):
    """Tutte le offerte (nuovo, usato, Seconda mano) dall'elenco offerte AOD: [(condizione, prezzo_euro)].
    Provato 11/12/2026: Beurer TL 30 -> Nuovo 49,99 / Usato - Come nuovo 35,79."""
    url = (f"https://www.amazon.{tld}/gp/product/ajax/aodAjaxMain/ref=dp_aod_ALL_mbc"
           f"?asin={asin}&pc=dp&experienceId=aodAjaxMain")
    t = subprocess.run(["curl", "-sL", "-A", UA, "-H", "Accept-Language: it-IT", url],
                       capture_output=True, timeout=60).stdout.decode("utf-8", "ignore")
    if re.search(r"validateCaptcha|Robot Check", t):
        raise RuntimeError(f"captcha amazon.{tld}")
    out = []
    for b in re.split(r'id="aod-(?:pinned-)?offer"', t)[1:]:
        s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", b[:12000]))
        c = re.search(r"(Usato - [A-Za-z ]+?condizioni|Usato - Come nuovo|Usato - Accettabile|Ricondizionato|Nuovo)", s)
        p = re.search(r"(\d+(?:\.\d{3})*,\d\d)\s?€", s)
        if c and p:
            out.append((c.group(1), float(p.group(1).replace(".", "").replace(",", "."))))
    return out


def fonte_ok(nome):
    return FONTI.get(nome, ("sconosciuto",))[0] == "ok"


def lux_a_distanza(lux, d_cm, lato1_cm, lato2_cm, d_nuova_cm=20.0):
    """Pannello come disco di area lato1*lato2: E = F / (pi*(r^2+d^2)) -> F costante.
    ponytail: modello lambertiano semplice; stima, non misura. Area = corpo lampada se manca il pannello (sovrastima)."""
    r2 = lato1_cm * lato2_cm / math.pi
    return lux * (r2 + d_cm ** 2) / (r2 + d_nuova_cm ** 2)


_TERAPIA = re.compile(r"lampad|\blux\b|luminoterap|fototerap|terapia della luce|light therapy|\bsad\b|luce (?:naturale|diurna)")


def _annunci(q):
    url = "https://www.subito.it/annunci-italia/vendita/usato/?q=" + urllib.parse.quote_plus(q)
    t = subprocess.run(["curl", "-sL", "-A", UA, url], capture_output=True, timeout=40).stdout.decode("utf-8", "ignore")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
    out = []

    def walk(o):
        if isinstance(o, dict):
            if "subject" in o and "urls" in o:
                out.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    if m:
        walk(json.loads(m.group(1)))
    return out


def _val(f, k):
    return ((f.get(k) or {}).get("values") or [{}])[0].get("value", "")


def usato_subito(modelli, pausa_s=3):
    """Lista di dict per gli annunci usati che parlano di luminoterapia. Il filtro fine resta umano."""
    import time
    righe, visti = [], set()
    for q in modelli:
        for a in _annunci(q):
            u = a["urls"].get("default", "")
            testo = (a.get("subject", "") + " " + a.get("body", "")).lower()
            if u in visti or not _TERAPIA.search(testo) or q.lower().split()[-1] not in testo:
                continue
            visti.add(u)
            f = a.get("features") or {}
            righe.append({"modello_cercato": q, "prezzo": _val(f, "/price"), "spedizione": _val(f, "/item_shipping_cost"),
                          "citta": ((a.get("geo") or {}).get("town") or {}).get("value", ""), "titolo": a["subject"],
                          "lux_nel_testo": "; ".join(re.findall(r"[\d.]+\s?lux[^.;\n]{0,50}", testo)[:3]), "url": u})
        time.sleep(pausa_s)  # ponytail: pausa fissa; aumentarla se Subito inizia a rispondere 403
    return righe


def _check():
    # Lumie Arabica: 10000 lux a 25 cm, corpo 38x13 cm -> ~14000 a 20 cm
    v = lux_a_distanza(10000, 25, 38, 13)
    assert 13500 < v < 14500, v
    assert abs(lux_a_distanza(10000, 20, 10, 10) - 10000) < 1e-6
    assert not fonte_ok("alibaba_1688") and fonte_ok("subito_curl") and not fonte_ok("mai_vista")
    c = classifica([{"modello_cercato": "beurer tl 30", "prezzo": "43 €", "spedizione": "1 €"},
                    {"modello_cercato": "lumie arabica", "prezzo": "15 €", "spedizione": ""},
                    {"modello_cercato": "beurer tl 90", "prezzo": "85 €", "spedizione": ""}])
    assert [r["modello_cercato"] for r in c] == ["lumie arabica", "beurer tl 30", "beurer tl 90"], c
    assert c[1]["verdetto"].startswith("sotto") and c[2]["verdetto"] == "non verificabile"
    m = misure_da_recensione("Es sind nicht 24 W sondern nur 15 W bei neutralweiß. Mit Luxmeter 16TSD Lux in 10cm Entfernung gemessen.")
    assert ("watt", 15.0) in [(a, b) for a, b, _ in m] and ("lux@10cm", 16000.0) in [(a, b) for a, b, _ in m], m
    assert misure_da_recensione("Bella lampada da 20W, consigliata.") == []  # nessuna parola di misura
    assert dict(da_fare_a_mano())["alibaba_1688"] and da_fare_a_mano(["subito_curl"]) == []
    print("ok", round(v))


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        _check()
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        modelli = sys.argv[1:] or list(MODELLI) + ["beurer tl 40", "beurer tl 90", "beurer tl 100", "philips energylight"]
        for r in classifica(usato_subito(modelli)):
            print(f'{r["prezzo_totale"]:>6.0f} € | lux20 {str(r["lux20"]):>6} | €/1000lux {str(r["euro_per_1000lux20"]):>6} | '
                  f'{r["verdetto"]:<20} | {r["titolo"][:45]} | {r["url"]}')
