![video organizer](assets/banner.jpg)

# video_organizer: organizzare migliaia di video di un prodotto

Modulo locale e gratuito: dato un insieme di video (titolo, descrizione, trascrizione) li divide in gruppi informativi, scopre da solo i prodotti citati e ordina i video da approfondire. Nessuna API a pagamento. Il calcolo pesante va eseguito su Kaggle (vedi `POLITICA_RISORSE.md`).

## Da zero, partendo dal nome di un prodotto
1. **Raccogli i metadati** dei video con gli strumenti gia' presenti nel progetto (`amazon_search/video/youtube_data.py`, `video_census.py`) e salvali in `meta.json`: `{id: {"title","description"?,"segments"?}}`.
2. **Facoltativo: profilo.** Un JSON `{intent, queries{lingua:[...]}, topics{nome:{pattern,relevance}}}` con `relevance` in `candidate|alternative|background|off_topic`. Si puo' far scrivere a un'AI dal solo nome del prodotto. Senza profilo il modulo scopre i gruppi e i prodotti ma non ordina per rilevanza.
3. **Lancia:** `python -m amazon_search.video_organizer meta.json --profile profilo.json --out risultati --cache cache_emb`
4. **Leggi:** `groups.json` (gruppi con parole caratteristiche), `ranking.csv` (prodotto, gruppo, priorita', temi, astensione), `selection.csv` (video diversificati da approfondire, piu' un campione dal rumore per stimare i falsi negativi), `report.json` (tempi, gruppi, rumore).

## Il comando unico (modalita' gratuita, senza AI)
`python -X utf8 -m amazon_search.video.video_pipeline "nome prodotto" --out cartella --request "cosa ti interessa" [--meta meta.json] [--evidence-db prove.db] [--frames 3] [--validation 60]`
- Senza chiave YouTube lo dice e usa yt-dlp (solo titoli); con `--meta` accetta metadati gia' raccolti (`{id: {title, description?, segments?}}`).
- Trascrizioni: cache, sottotitoli locali (`--subs-dir`), yt-dlp; il costo e' contato (`transcripts.py`). Supadata a pagamento solo con `allow_paid=True` da codice.
- Senza il modello e5 gia' scaricato usa un embedding a hash (non capisce i sinonimi); la rilevanza (`relevance.py`) funziona comunque sul testo.
- `--evidence-db`: estrae prove con citazione identica (`learning/rules.py`, nessun modello); `--llm-model` usa un modello locale gia' presente.
- `--frames N`: controlla i fotogrammi dei video incerti (`frame_check.py`): foglio-contatti sempre, OCR se c'e' Tesseract, modello vision solo con `--vision` e OPENROUTER_KEY.
- `--validation N`: `DA_GIUDICARE.csv` (senza ranking) + set refbench NON validato (`validation_set.py`).

## Atomi, gruppi, relazioni

![livelli](assets/livelli.jpg)

Livello 0: i video (atomi). Livello 1: gruppi, prodotti e tipi di contenuto scoperti dal modulo (atomi di secondo livello). Livello 2: relazioni tra gruppi e richieste. I video non assegnati (rumore, `-1`) sono dichiarati, non nascosti; quelli gialli sono gli atomi scelti per l'approfondimento. Le immagini si rigenerano con `docs/assets/src/gen.py` e `fx.py`.

## Cosa fa
Embedding `intfloat/multilingual-e5-small` (MIT) → prodotti scoperti per forma e tokenizer → embedding con i prodotti mascherati → UMAP + HDBSCAN (numero e dimensione dei gruppi liberi, `-1` = rumore dichiarato) → etichette deboli dal profilo + classificatore multilabel su embedding con astensione → fusione dei punteggi con RRF → selezione per gruppo con MMR.

## Misurato (Kaggle, solo titoli; riferimenti non validati)
| | V2 (TF-IDF + KMeans) | video_organizer |
|---|---|---|
| Stabilita' tra due seed (ARI) | 0,31 | 0,97 |
| Gruppo piu' grande | 40% del corpus | 10% |
| Gruppi leggibili (firmware, scheda SD, test notturno, classifiche) | no | si' |
| Tempo / RAM (1.320 titoli) | 3 s / 126 MB | 83 s / 2,7 GB |
| Macro-F1 tema fototerapia vs etichette AI | 0,56 | 0,69 |

## Limiti noti
- La qualita' del **ranking** non e' validata: manca un campione annotato. Prima di fidarsi, usare `refbench`.
- Resta qualche gruppo per marca (nomi brevi o numerici sfuggono alla scoperta prodotti).
- Costo in tempo e RAM molto superiore al V2: usare Kaggle per corpora grandi.
- Le etichette di confronto sono silver/non validate; l'accordo tra AI non prova la correttezza.
