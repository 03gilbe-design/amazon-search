# Strumenti disponibili e riusabili (ricognizione del 10/12/2026, sola lettura)

## Nel repository (moduli YouTube/video gia' presenti)
| Modulo | Cosa fa |
|---|---|
| `youtube_data.py` | client YouTube Data API in sola lettura, con cache locale e quote prudenti |
| `video_channel_discovery.py` | scoperta ripresa dalle playlist pubbliche dei canali |
| `video_census.py`, `video_triage.py`, `video_provenance.py` | censimento, coda di revisione offline, provenienza e ordine dei video non risolti |
| `video_group_titles.py` | raggruppa titoli per frasi condivise (base lessicale; `video_organizer` la supera con gli embedding) |
| `video_comment_triage.py` | ispeziona i commenti pubblici di un lotto di video ambigui |
| `video_ingest_batch.py`, `video_compare_labels.py` | validano lotti di revisione cieca e confrontano etichette indipendenti con il riferimento |
| `video_discovery.py`, `video_review.py` | criteri d'acquisto da trascrizioni con timestamp; claim estratti dalle recensioni vere |
| **`video_organizer.py`** (nuovo) | gruppi, prodotti scoperti, priorita' e selezione diversificata |
| **`refbench.py`** (nuovo) | riferimento versionato: gold/silver/non validato, evidenze per tipo di compito, contaminazione |

## Da riusare dal lavoro precedente sugli smart ring (locale, non nel repo)
Estrazione di claim con grounding obbligatorio da trascrizioni; scarico di descrizioni e commenti; raccolta difensiva con verifica a ogni passo; pool di provider LLM autogestito; RAG locale BM25 senza dipendenze; verifica dei frame con OCR e test di visione sui grafici; matrice pairwise prodotto-contro-prodotto per tema; classificazione euristica del tipo di fonte dal titolo. Dati: circa 9.600 claim su 201 video, 569 trascrizioni, embedding dei claim gia' calcolati.

## Gia' installato ma non ancora sfruttato
`sentence-transformers` (verificato 11/12: NON importabile con Python 3.10 ne' 3.12), `umap-learn`, `scikit-learn` (HDBSCAN, KMeans), `rapidfuzz`, `onnxruntime`, `spacy`.

## Fonti dati e ricerca prodotti (`amazon_search/fonti.py`, 11/12/2026)
| Funzione | Cosa fa |
|---|---|
| `FONTI` | registro: quale fonte funziona, e' bloccata o inutile (data e motivo); `fonte_ok(nome)` |
| `A_MANO`, `da_fare_a_mano()` | per ogni fonte bloccata, cosa fa l'utente a mano nel browser |
| `misure_da_recensione()` | watt e lux MISURATI dagli acquirenti nelle recensioni (smaschera dichiarazioni false) |
| `recensioni_amazon(asin, tld)` | recensioni dalla pagina prodotto amazon.it/.de/.fr/.es via curl (CAPTCHA dopo ~5 richieste) |
| `usato_subito()`, `MODELLI`, `classifica()` | usato su Subito.it + dati ufficiali di marca -> lux a 20 cm ed euro per lux |
| `lux_a_distanza()` | riporta lux dichiarati a un'altra distanza (pannello come disco) |
Autoverifica: `python -m amazon_search.fonti --check`.

## Infrastruttura
Kaggle (CPU/GPU gratuita, notebook privati), Google Drive tramite `rclone`, GitHub. Regole d'uso: `POLITICA_RISORSE.md`.

## Benchmark riproducibili
`benchmarks/kaggle/`: gli script usati su Kaggle (richiedono dataset privato non incluso).
`benchmarks/kaggle/trascrizioni_youtube_kaggle.py`: trascrizioni YouTube su kernel Kaggle CPU, aggira il 429 dell'IP di casa (12/14 al primo giro). Usare il kaggle.exe di Python 3.12.
