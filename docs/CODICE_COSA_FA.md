# Codice verificato - cosa fa davvero amazon_search/

Verifica fatta leggendo il codice (Read/Grep, import analizzati con `ast` senza eseguire il repo), 10/12/2026.
Repo: il repository. Nessuna modifica, nessuna API, nessuna spesa.
Dove non ho potuto provare: scritto "non verificato".

## 0. Tre fatti che cambiano il quadro

1. **Il pacchetto e' due progetti incollati.**
   - Progetto A: ricerca prodotti Amazon (`main`, `pipeline`, `searcher`, `specs`, `dedup`, `scoring`, `html_gen`...). E' generico.
   - Progetto B: "video" (`video_*`, `youtube_data`, `refbench`). Il 70% e' **cablato su un solo caso, la fototerapia / lampade a luce bianca e rossa**. Non e' generico come dice la scheda.
2. **Esiste un sottopacchetto `amazon_search/learning/` (1265 righe, 10 file) che ne' la scheda ne' MAPPA.md citano.** E' non tracciato da git (`?? amazon_search/learning/`).
3. **MAPPA.md (committata) e' gia' vecchia rispetto alla cartella.** Dice che la radice e' stata ripulita il 10/12. Ma in radice ci sono di nuovo file non tracciati: `video_map*.py`, `make_video_pdf.py`, `aggiorna_consegna.py`, 8+ `.md` di stato, `*.html` di animazioni, `*.json` di prova. Alcuni `.py` (`scratch_*`, `bass_quality.py`, `build_sleep_*`, `test_subwoofer_mock.py`) sono in `.gitignore`.

---

## 1. Modulo per modulo

Legenda stato: F = funzionante (usato dal flusso o testato), S = sperimentale, M = morto (nessun import dal resto), SC = scollegato ma con CLI propria (si lancia a mano).
Livello: quello che il codice FA, non quello che dice MAPPA.md.

### Orchestrazione / infrastruttura

| Modulo | Cosa fa (vero) | Input -> Output | Livello (e MAPPA) | Stato | Esterno |
|---|---|---|---|---|---|
| `__main__` | Mette la home in fondo a `sys.path` (evita `rich.py` rubato in home) e chiama `main.main()` | argv -> - | orchestrazione (ok) | F | - |
| `main` | CLI `click`: ricerca, `--quota`, `--cache-status`, `--test`, `--discover-video`, `--video-research`; tabella a terminale + HTML | query + opzioni -> HTML in `~/amazon_search_reports/` + tabella | orchestrazione (ok) | F | SerpAPI, Canopy, Groq (opz.) |
| `pipeline` | Unico flusso: cerca -> escludi "junk" -> pull ASIN manuali -> specs -> dedup (3 livelli) -> claim video (solo se `videos=True`) -> feature-fit -> categorie (cluster visivo) -> AI-rank -> varianti query | query -> `SearchResult` (dataclass) | orchestrazione (ok) | F | quelle dei moduli chiamati |
| `config` | Carica chiavi da `~/.tiktok_keys` e `~/.env` in `os.environ`, con alias GROQ/GEMINI/RAINFOREST | file chiavi -> env | infrastruttura (ok) | F | - |
| `config_search` | Costanti: timeout, soglie quota, 3 query di test, preset categorie `neck` | - | infrastruttura (ok) | F | - |
| `logger` | Log jsonl ricerche `~/.amazon_search_log.jsonl` | -> file | infrastruttura (ok) | F | - |
| `cache` | Cache disco 1 ora, per query, `~/.amazon_search_cache/` | json | **atomi/infrastruttura** (ok) | F | - |
| `quota` | Contatore crediti mensili per API (`~/.amazon_quota.json`), blocca prima del limite gratuito | json | infrastruttura (ok) | F | - |
| `llm` | Ordina i prodotti per qualita'/prezzo e scrive 1-2 frasi di consiglio; rotazione su ~15 chiavi Groq/Cerebras/OpenRouter | prodotti -> ordine + frase | **relazioni** (MAPPA: orchestrazione, fuori posto) | F | Groq, Cerebras, OpenRouter (chiavi, tier gratuiti) |
| `night_runner` | Batch notturno da `queries.txt`: retry, resume (`state.json`), tetto budget, 1 HTML per query | `queries.txt` -> `~/amazon_search_out/*.html` + `runner_log.jsonl` | orchestrazione (ok) | SC (nessuno lo importa; `python -m amazon_search.amazon.night_runner`). **Default rotto**: cerca `amazon_search/queries.txt`, che non esiste (il file e' in radice): serve `--queries` | SerpAPI |

### Atomi (raccolta)

| Modulo | Cosa fa (vero) | Input -> Output | Livello | Stato | Esterno |
|---|---|---|---|---|---|
| `searcher` | Cerca su Amazon: SerpAPI (~60 prodotti per 1 credito), fallback scraping SERP diretto; prezzo netto da coupon; stima marca; cache | query, filtri -> lista `AmazonProduct` | atomi (ok) | F | **SerpAPI** (250 crediti/mese) |
| `specs` | Scheda tecnica per ASIN: Canopy, poi Rainforest; cache disco per ASIN | ASIN -> titolo/bullet/specs | atomi (ok) | F | **Canopy** (100/mese), **Rainforest** |
| `imagecache` | Scarica miniature/foto Amazon, le salva in `~/.amazon_report_cache`, le converte in data-URI per HTML autonomo | ASIN/URL -> file locali | atomi (ok) | F | scraping pagine Amazon |
| `brightdata` | **Non raccoglie nulla.** Controlla saldo e legge il catalogo scraper del MCP Bright Data; `run_collection()` fa `raise PermissionError` (budget 0). Contiene anche `Credential` (lettura Windows Credential Manager) riusata da `youtube_data` | token -> `provider_brightdata_catalog.json` | **infrastruttura/ricognizione** (MAPPA: atomi, sbagliato) | S (solo Windows, ctypes) | Bright Data (sola lettura) |
| `youtube_data` | Client YouTube Data API v3 con cache SQLite 24h e tetto locale (90 search/giorno, 9000 altre); solo endpoint in lista bianca | query/id -> JSON | atomi (ok) | F (testato) | **YouTube API key** (Windows Credential Manager o `YOUTUBE_API_KEY`) |
| `video_census` | Cerca ~15 query FISSE su lampade luce bianca/rossa, classifica ogni video con regex (`modello_obiettivo`, `luce_bianca`, `luce_rossa`, `pista_misura`...) | `--out cartella` (+ legge file fissi in `~/amazon_search_out/light_therapy_*`) -> `catalogo.csv`, `checkpoint.json`, `metadata.json` | atomi + classificazione; **NON generico** | SC (usato solo da `video_comment_triage` per `signals`) | YouTube API |
| `video_channel_discovery` | Dai canali di video noti scarica le playlist "caricamenti" e tiene i titoli che matchano regex SAD/lampade | cartella -> `metadata_video_canali.json`, `caricamenti_canali_paginati.csv` | atomi; **specifico fototerapia** | M (nessun import, CLI) | YouTube API |
| `enrich` | Albero di query (Groq) -> Tavily -> scrape Firecrawl / trascrizione Supadata -> estrazione campi con Groq citando la fonte | topic+campi -> dict | atomi/relazioni (MAPPA non lo cita) | **M nel flusso**: la `pipeline` non lo chiama; solo `tests/test_core.py` importa `text_ok`. Il README lo descrive male ("optional AI ranking") | Groq, Tavily, Firecrawl, Supadata |
| `spec_parser` | Regex per specifiche di **subwoofer auto** (altezza, RCA, amplificato, W, ohm) | titolo -> dict | atomi; **specifico subwoofer** | M (solo `test_subwoofer_mock.py`, ignorato da git) | - |

### Gruppi (organizzare)

| Modulo | Cosa fa (vero) | Input -> Output | Livello | Stato | Esterno |
|---|---|---|---|---|---|
| `dedup` | Famiglie di prodotti uguali: pHash foto (anche specchiate), impronta numerica delle misure nel titolo, SIFT per stessa cosa in scena diversa, fiducia "rebrand" | immagini/titoli -> famiglie con spread prezzo | gruppi (ok) | F | `imagehash`, `opencv` (opz.) |
| `video_organizer` | Embedding multilingual-e5, scopre codici modello e marche dai titoli, UMAP+HDBSCAN (rumore=-1), etichette deboli + classificatore con astensione, RRF, MMR | `meta.json` (+ profilo) -> `ranking.csv`, `selection.csv`, `groups.json`, `report.json` | gruppi + (ordinamento: relazioni). **Generico**, e' il modulo piu' vicino a quanto dice la scheda | F (4 test; **nessun import dal pacchetto**, nessun flag nel CLI `main`; si lancia `python -m amazon_search.video_organizer` o nei benchmark Kaggle) | `sentence-transformers`, umap, sklearn. Nessuna API. `'chiamate_esterne': 0` e' una **costante scritta a mano**, non una misura |
| `video_group_titles` | Raggruppa i video "ambigui" per frasi di 2-3 parole in comune nel titolo (nessun embedding) | `coda_video.csv` -> `gruppi_ambigui_titoli.csv` | gruppi, ma **euristica lessicale** | M (CLI; richiede output di `video_triage`) | - |
| `video_triage` | Smista ogni video del catalogo in passi (`usa_trascrizione_esistente`, `controlla_segmento_misura`, `tema_provvisorio`...) con regex **su luce bianca/rossa/sveglia luminosa/maschera LED**; includere `OFF_TOPIC_TITLES` per due categorie YouTube | `catalogo.csv`+metadati+revisioni -> `coda_video.csv` | gruppi/scrematura; **NON generico** | M (CLI) | - |
| `query_suggest` | Varianti di query: deterministiche (token piu' frequenti nei titoli) + AI | prodotti -> lista query | **atomi/ingresso** (MAPPA: gruppi, fuori posto) | F (via `--suggest-queries`) | `llm` |
| `montage` | Griglia numerata di miniature (PNG) + 4 grafici scatter PCA/grafo cluster | immagini -> PNG | **rendering** (MAPPA: gruppi, fuori posto). Dei 5 `build_*` solo `build_montage` e' chiamato (da `main --montage`); `build_*_scatter/cluster_graph` non sono importati da nessuno nel repo | F (parte) / M (resto) | Pillow, numpy |

### Relazioni (confrontare / decidere)

| Modulo | Cosa fa (vero) | Input -> Output | Livello | Stato | Esterno |
|---|---|---|---|---|---|
| `scoring` | (a) feature-fit per parole chiave, (b) esclusione "junk", (c) `categorize` per keyword, (d) `visual_cluster` (colore medio + TF-IDF titolo), `refine_large_clusters`, `merge_similar_clusters` | prodotti -> punteggi/categorie | **meta' gruppi (c,d), meta' relazioni (a,b)**. MAPPA: tutto relazioni | F | Pillow |
| `evidence_score` | Punteggio con peso decrescente per posizione (nato dagli INCI delle creme occhi) | lista ordinata + attivi -> score per categoria | relazioni; **docstring dice "NOT wired into the pipeline"** | **M** (nessun import) | - |
| `video_review` | (1) cerca video (YouTube API, poi `yt-dlp`), (2) trascrizioni (Supadata, poi yt-dlp) + flag link affiliato, (3) estrae "claim" con Groq (prompt **cablato su dashcam**: "night license plate, rear camera...") | query -> `videos.json`, `transcripts/`, `claims.jsonl` | atomi + relazioni. **E' tra i piu' usati dal CLI** (`--video-research`) | F. `extract_claims` e `coverage` non sono chiamati dal CLI; la `pipeline` legge solo `claims.jsonl` gia' esistenti | YouTube API, **Supadata**, Groq, `yt-dlp` |
| `video_discovery` | Dalle trascrizioni (con secondi) trova "criteri d'acquisto" a finestre; il 2o passaggio verifica ogni scoperta contro le didascalie citate; riprende da dove era rimasto | `trascrizioni_timestamp.json` -> JSON con evidenze e link `&t=NNs` | relazioni (ok). **E' un LLM**, non un algoritmo locale | F (testato; flag `--discover-video`) | **Groq** (chiave) |
| `video_compare_labels` | Confronta etichette JSONL di un'altra AI con riferimento rivisto (matrice di confusione). `TOPICS` fisso: bianca/rossa/altro | CSV + JSONL -> JSON accordi | relazioni; **specifico fototerapia** | SC (importato da `video_ingest_batch`) | - |
| `video_ingest_batch` | Valida i lotti di risposte cieche e li salva come "pareri esterni" | zip + risposta -> JSON | relazioni; specifico (usa `VALID` di fototerapia) | M (CLI) | - |
| `video_provenance` | Esporta da quali query e pagine e' arrivato ogni video e riordina la coda | `checkpoint.json`+`coda_video.csv` -> `provenienza_video.csv` | relazioni | M (CLI) | - |
| `video_comment_triage` | Legge 20 commenti per video ambiguo e cerca segnali (lux, cm...) con le regex di `video_census` | `catalogo.csv` -> `indizi_commenti.json` | atomi; specifico fototerapia | M (CLI) | YouTube API |
| `refbench` | Schema SQLite append-only (trigger che vietano UPDATE/DELETE) per riferimenti gold/silver, accordo, snapshot, run, valutazioni. Classe `RefBench`, **nessuna CLI** | Python API -> SQLite | relazioni (ok). Generico davvero | F come libreria (25 metodi, `test_refbench.py`); **nessun flusso lo chiama**, solo i benchmark Kaggle | numpy, sklearn |
| `report` | Wrapper di `pipeline.run()` che restituisce lista di dict (+ PDF via Chrome headless). CLI minima | query -> dict/JSON | **orchestrazione** (MAPPA: relazioni, sbagliato) | F (usato da `night_runner`) | - |
| `render` | Mattoni HTML (Tag, Metric, Card, Section) con SVG | oggetti -> HTML autonomo | rendering (ok) | F (solo `night_runner`) | - |
| `html_gen` | Report HTML mobile-first completo (1021 righe, stelle, famiglie dedup, grafico prezzi, escludi, benchmark) | `SearchResult` -> HTML | rendering (ok) | F | - |

### Sottopacchetto `learning/` (assente da MAPPA e scheda)

Docstring: "never calls hosted LLM APIs". Archivio SQLite append-only (`store.py`, 506 righe) per prove storiche e correnti, con provenienza.
- `cli.py`: sottocomandi `import` (JSONL/CSV/Parquet), `extract` (atomi/relazioni dalle recensioni con **modello locale Transformers**), `classify` (main_product/accessorio/ricambio/bundle), `report`. Comando: `python -m amazon_search.learning <import|extract|classify|report> --db ...`.
- `semantics.py`: vocabolario di relazioni (CAUSE_HYPOTHESIS, SUPPORTS, CONTRADICTS, MEASURES, MEDIATES, MODERATES, REQUIRES, COMPENSATES...) e validazione che la citazione sia **copiata alla lettera** dalla recensione.
- `identity.py`, `sampling.py` (campione stratificato per popolarita'), `metrics.py` (frequenza, importanza e qualita' prove tenute separate), `light_census.py` (importa il censimento luce, **dataset fisso `light_therapy_amazon_it_20261210`**).
- Stato: sperimentale, non tracciato da git, `tests/test_learning.py` presente (non eseguito da me).

---

## A. Confronto con PROGETTO_COSA_FA.md

### Sbagliato
| Cosa dice la scheda | Realta' | Prova |
|---|---|---|
| "0 chiamate a pagamento" (Numeri veri) | Falso per il progetto intero. Il flusso Amazon usa SerpAPI/Canopy/Rainforest (crediti con tetto in `quota.py`), `video_review` usa Supadata e Groq, `llm.py` usa Groq/Cerebras/OpenRouter. Vero solo per `video_organizer`, e li' `0` e' una costante | `quota.py` righe 13-16; `llm.py` righe 20-36; `video_organizer.py` riga `'chiamate_esterne': 0` |
| `cache, quota` nella fase "scaricare YouTube" | `cache.py`/`quota.py` sono dell'Amazon (SerpAPI/Canopy). Per YouTube la cache e la quota stanno **dentro `youtube_data`** (SQLite) | `youtube_data.py` righe 38-52, 61-76 |
| "scoprire i criteri ... dalle trascrizioni capisce cosa conta" (video_discovery, presentato come algoritmo) | E' un LLM (Groq) con prompt fisso + secondo passaggio LLM di verifica | `video_discovery.py` `PROMPT`/`REVIEW`; `main.py` chiama `_groq_json` |
| `video_triage`, `video_comment_triage` = "scremare" generico | Regex cablate su luce bianca/rossa/sveglia/maschera LED | `video_triage.py` righe 14-45 (`WHITE_TITLE`, `RED_TITLE`, `SUNRISE_TITLE`) |
| `video_channel_discovery` = scaricare in generale | Filtra solo titoli SAD/lampade | `video_channel_discovery.py` `CANDIDATE` |
| `video_group_titles` come "raggruppare" per tipo (test, confronto, guida...) | Raggruppa solo per frasi di 2-3 parole in comune nei titoli; i tipi di contenuto non esistono nel codice | `video_group_titles.py` `phrases()` |
| `video_provenance`, `video_compare_labels` = "confrontare prodotto contro prodotto, affermazione contro prova" | Il primo esporta da quale query viene un video; il secondo confronta etichette di 2 AI sul tema fototerapia | `video_provenance.py` `main`; `video_compare_labels.py` `TOPICS` |
| `evidence_score` = confrontare affermazione/prova | Punteggio posizionale degli ingredienti INCI; nessun uso | `evidence_score.py` docstring righe 1-6 |
| `scoring` = "ordinare" video per utilita' | `scoring` ordina/categorizza **prodotti Amazon** (keyword, colore, TF-IDF), non video | `scoring.py` firme `feature_fit_score(product, ...)`, `visual_cluster(products, images)` |
| `searcher` -> "specifiche tecniche" | Le specifiche le prende `specs` (Canopy/Rainforest), non `searcher` | `searcher.py` vs `specs.py` |
| "Riferire: un unico report HTML" | Vero per `main`; ma ci sono **due** generatori HTML separati (`html_gen` per `main`, `render` per `night_runner`) | `main.py` import `generate_report`; `night_runner.py` import `render` |
| Fase "Atomi: scaricare video" cita `video_census` come "metadati, descrizioni, commenti e sottotitoli" | Fa ricerca + classificazione regex; i commenti li legge `video_comment_triage`, i sottotitoli `video_review` | `video_census.py` `classify()` |

### Esagerato
- "Il motore precedente era instabile (0,31); il nuovo e' stabile (0,97)": numero presente in `docs/VIDEO_ORGANIZER.md` ma e' un confronto con "V2 (TF-IDF + KMeans)" su titoli, con **riferimenti non validati** (lo dice il doc, sezione "Limiti noti"). Non e' un risultato generale.
- "Sui video con trascrizione il ranking cambia" e "ranking: video utili circa 27%": il doc stesso dice che **la qualita' del ranking non e' validata**.
- "astenersi" come capacita' del progetto: e' presente solo in `video_organizer` (`abstain_topic`) e solo quando c'e' un profilo.
- "senza fissarne il numero": vero per HDBSCAN, ma `discover_groups` ha `min_size=8` (default `min_group`) e `n_components`/`n_neighbors` limitati.
- `video_organizer` come perno del progetto: **nessun altro modulo lo importa** e `main.py` non lo espone.

### Mancante (la scheda non lo dice)
Vedi B. In piu': tutto il blocco video e' cablato su fototerapia e dashcam; il progetto e' in realta' due prodotti.

### Non verificato
- "1.320 video in 38 gruppi in 83 secondi su GPU gratuita": 1.320 titoli e 83 s sono in `docs/VIDEO_ORGANIZER.md`; **"38 gruppi" non lo trovo nel repo**; "GPU" non e' scritta nel doc (il benchmark usa `cuda` se disponibile).
- "campione cieco di 200 video / 27% / 562 video come il caso": 562 e' in `STATO_LAVORO_MAPPA_VIDEO.md` ("562 selezionati"); "come il caso" e "27%" non li trovo.
- "i video con trascrizione nel 10% migliore passano da 25 a 61": non lo trovo nel repo (puo' stare in output Kaggle non presente).
- "Calcolo pesante su Kaggle, dati su Drive, codice su GitHub": e' politica in `docs/POLITICA_RISORSE.md`; nel codice c'e' solo `VO_DEVICE` e i 2 script `benchmarks/kaggle/`.

---

## B. Capacita' vere che la scheda non cita

1. **Dedup a 3 livelli** con confidenza: foto (pHash, anche specchiata), misure nel titolo (rebrand), SIFT per lo stesso oggetto rifotografato in una scena. Segnale "marchio inventato" (`pseudo_brand_score`). Solo "togliere doppioni" e' citata, senza questo.
2. **Cluster visivo di prodotti**: colore medio + TF-IDF + raffinamento/fusione (`scoring.visual_cluster`, `refine_large_clusters`, `merge_similar_clusters`), con preset di categorie (`neck`).
3. **Campionamento negativo** ("junk"): esclusi mostrati nel report con il motivo, non nascosti (`exclusion_reason`, sezione `_excluded_section`).
4. **Prezzo netto reale** con coupon (`compute_net_price`) e fasce di prezzo in parallelo (`--price-bands`).
5. **Consiglio AI e ordine per qualita'/prezzo** separati dal feature-fit (regola: mai fusi in un punteggio).
6. **Varianti di query** gratis (token dai titoli) + AI.
7. **Gestione quota/cache/log** con tetti sotto il piano gratuito; fallback allo scraping a 0 crediti.
8. **Batch notturno** con resume, retry, budget (`night_runner`), `web UI` Flask (`webui/app.py`, ~1500 righe: report, categorizzazione, esporta duplicati, `scene_match` SIFT, impostazioni).
9. **Archivio locale di prove** `learning/` (importazione append-only, estrazione di atomi/relazioni con modello **locale**, 12 tipi di relazione, citazione verbatim obbligatoria, campionamento stratificato). E' la parte piu' vicina all'idea "atomi -> relazioni" e non e' nella scheda.
10. **Riferimento versionato** `refbench`: gold/silver/unvalidated/contested, l'accordo tra AI non promuove mai a gold, split dev/test per gruppo, log di lettura del test. La scheda lo cita in una riga.
11. **Provenienza**: link `&t=NNs` e didascalie citate per ogni scoperta (`video_discovery`), flag link affiliato (`video_review._detect_affiliate_fast`), flag "paid product placement" della YouTube API.
12. **Pipeline di revisione video con checkpoint**: census -> triage -> commenti -> provenienza -> gruppi ambigui -> lotti ciechi esterni (`video_ingest_batch`); tutta ripartibile (file `.tmp` + `replace`).
13. **Catalogo Bright Data a spesa zero** (`brightdata`, `scripts/brightdata_registry.py`): `run_collection` e' bloccata di proposito.
14. **Esperimenti** in `experiments/`, `scripts/` (night noise lab, ESCI, SIFT tuning, generatori di animazioni SVG).

---

## C. Duplicati e ordine (PROPOSTA, non eseguita)

Ordinata per rischio, dal piu' sicuro. Verifica basata sui miei import (`ast`), fuori dalle cartelle `.claude`, `experiments`.

### Rischio zero (non e' importato da nessuno, nemmeno dai test)
1. `amazon_search/evidence_score.py`: nessun import, docstring "NOT wired". Candidato a `experiments/`.
2. `amazon_search/video_channel_discovery.py`: nessun import, cablato su fototerapia. A `experiments/` o a una cartella `casi/fototerapia/`.
3. Radice: `scratch_*.py` (11), `bass_quality.py`, `build_sleep_*.py`, `test_subwoofer_mock.py`: gia' in `.gitignore`. Spostarli in `private/` o cancellarli.
4. Radice: `*.html` di animazioni (`agent_animations*.html`, `svg_gallery*.html`, `test_buttons.html`, `heatmap_eyetrack.html`) e `*.json` (`tree_search_results.json`, `github_dynamic_tree_search.json`) a `docs/assets/` o `experiments/`.
5. Radice: gli 11 `STATO_LAVORO*.md`/`HANDOFF*.md`/`README_STATO.md`: raccogliere in `docs/stato/`. Attenzione: `HANDOFF_BILANCE_ADATTIVE.md` cita righe di `video_map.py` (numeri di riga).

### Rischio basso (importati solo da test o da un modulo; spostare insieme)
6. `spec_parser` (solo subwoofer): usato solo da `test_subwoofer_mock.py` (ignorato). Se si sposta, nessun import del pacchetto si rompe. `README.md` lo elenca come "technical spec extraction": correggere il README.
7. `enrich`: nessun import dal flusso; `tests/test_core.py` importa `text_ok` da li'. Spostando serve aggiornare il test.
8. Gruppo "caso fototerapia" = `video_census`, `video_triage`, `video_comment_triage`, `video_provenance`, `video_group_titles`, `video_compare_labels`, `video_ingest_batch`, `learning/light_census.py`. Si importano tra loro (`video_comment_triage` -> `video_census`; `video_ingest_batch` -> `video_compare_labels`), nessuno dal resto. Si possono spostare **tutti insieme** in un sottopacchetto (es. `amazon_search/casi_luce/`); i comandi `python -m amazon_search.video.video_triage ...` cambierebbero nome. Nota: `video_census` legge percorsi fissi in `~/amazon_search_out/light_therapy_*`.
9. `montage`: lasciare `build_montage` (usato da `main`); `build_color/word/palette_scatter` e `build_cluster_graph` non importati da nessuno nel repo.

### Duplicati veri (da unificare, non da spostare)
10. **Due generatori HTML**: `render.py` (usato da `night_runner`) e `html_gen.py` (usato da `main`). Il secondo e' 1021 righe e contiene anche `_card`, `_stars`, `_slug` che il primo rifa.
11. **Pipeline YouTube ripetuta tre volte**: `video_review.py` (ricerca+trascrizioni+claim), `video_census.py` (ricerca+classifica), e in radice `video_map.py`/`video_map_*.py` (ricerca, sottotitoli, claim con categorie fisse), piu' `scripts/mappa_lampade_video.py` che importa `video_map.vtt_to_segments`. Quattro posti dove si scaricano sottotitoli e si chiama Groq.
12. **Caricamento chiavi**: `config.py` (`setup_env`), `enrich.py` (`_load_keys`), `video_review.py` (`_all_groq_keys`), `llm.py` (`_PROVIDERS`). Quattro elenchi di nomi chiave Groq, non uguali (es. `enrich` ha GROQ_API_KEY5-7, `llm` ha CEREBRAS/OPENROUTER).
13. **Due `main` per "scoprire criteri"** dentro `main.py` (`--discover-video` e `--video-research`) con codice quasi uguale per la rotazione chiavi.
14. **Copie vecchie del pacchetto** in `.claude/worktrees/amazon-improvements/` e `.claude/worktrees/lessons-write/` (stessi nomi `amazon_search/*.py`). Il worktree `amazon-improvements` risulta anche modificato in git (` M`). Non toccare senza capire se contengono lavoro non fuso.
15. `night_runner.py` e' **tracciato e contemporaneamente in `.gitignore`**: la regola e' inutile per i file gia' tracciati.

### NON spostare / NON rinominare (rompe import o Kaggle)
- `video_organizer.py` e `refbench.py`: gli script Kaggle (`benchmarks/kaggle/bench_*.py`) li importano **come moduli top-level** (`import video_organizer as vo`, `from refbench import RefBench`) dopo averli caricati nella stessa cartella di input. Rinominarli o cambiarne le firme (`organize`, `RefBench`) rompe i notebook senza che nessun test del repo se ne accorga.
- `youtube_data.py` (importa `Credential` da `brightdata`) e `brightdata.py`: legati tra loro; `brightdata` e' anche importato da `scripts/brightdata_registry.py` e `tests/test_brightdata.py`.
- `pipeline`, `searcher`, `scoring`, `specs`, `imagecache`, `dedup`, `quota`, `cache`, `config*`, `logger`, `llm`: importati dal flusso principale e da `webui/app.py` e `scripts/`; qualunque spostamento tocca molti import.
- `__main__.py`: ha un trucco su `sys.path` per via di `rich.py` in home; non cambiare.

---

## D. Azione del software -> modulo -> comando

Tutti da lanciare dalla radice del repo (il pacchetto sta un livello sotto). Verificato leggendo `argparse`/`click`/`__main__`; **nessun comando e' stato eseguito**.

| Azione | Modulo | Comando | Note |
|---|---|---|---|
| Cercare prodotti su Amazon e fare il report HTML | `main`, `pipeline`, `searcher`, `html_gen` | `python -m amazon_search "subwoofer 200W" --max-price 120 --min-stars 4` | richiede `SERPAPI_KEY`; apre con `termux-open` solo se esiste |
| Con specifiche tecniche | `specs` | `... --specs` | consuma Canopy |
| Togliere doppioni (foto, misure) | `dedup` | `... --dedup` ; `--deep-dedup` per SIFT (lento, serve opencv) | scarica immagini |
| Escludere "junk" e forzare ASIN | `scoring` | `... --junk "cuscino" --pull-asin B0XXXXXXXX` | |
| Criteri e categorie | `scoring` | `... --criteria "regolabile,traspirante"` ; `--categorize-preset neck` ; `--categorize "A:kw1,kw2\|B:kw3"` | |
| Fasce di prezzo | `pipeline` | `... --price-bands "5-15,15-30,30-60"` | 1 credito per fascia |
| Griglia miniature | `montage` | `... --montage` | |
| Varianti di query | `query_suggest` | `... --suggest-queries` | |
| Senza AI | `llm` | `... --no-llm` | |
| Vedere quota / cache / log | `quota`, `cache`, `logger` | `python -m amazon_search --quota` ; `--cache-status` ; `--clear-cache` ; `--log-summary` ; `--clear-log` | |
| Test di ricerca (3 query) | `config_search` | `python -m amazon_search --test` | consuma SerpAPI |
| Batch notturno | `night_runner` | `python -m amazon_search.amazon.night_runner --queries queries.txt --budget 30 --out C:/amz_out` | default `amazon_search/queries.txt` non esiste: passare `--queries` |
| Lista rapida in terminale / JSON | `report` | `python -m amazon_search.amazon.report "subwoofer underseat" --specs --n 12 --json out.json` | |
| Cercare video e trascrizioni | `video_review` | `python -m amazon_search "dashcam" --video-research cartella_out` | usa YouTube API, poi yt-dlp; se c'e' Groq lancia anche la scoperta criteri |
| Scoprire criteri dalle trascrizioni | `video_discovery` | `python -m amazon_search "scenario d'uso" --discover-video trascrizioni_timestamp.json --discovery-output out.json [--video-id ID] [--from-second N] [--discovery-windows 6]` | serve Groq |
| Organizzare video in gruppi + priorita' | `video_organizer` | `python -m amazon_search.video_organizer meta.json [--profile p.json] [--out cartella] [--budget 60] [--cache dir]` | serve `sentence-transformers`, umap, sklearn; lento su CPU |
| Censire video fototerapia | `video_census` | `python -m amazon_search.video.video_census --out cartella [--pages 3] [--query "..."] [--offline]` | legge file fissi in `~/amazon_search_out` |
| Scremare coda video | `video_triage` | `python -m amazon_search.video.video_triage cartella` | cartella con `catalogo.csv`, `metadata.json` |
| Indizi dai commenti | `video_comment_triage` | `python -m amazon_search.video.video_comment_triage cartella [--limit 8]` | |
| Provenienza video | `video_provenance` | `python -m amazon_search.video.video_provenance cartella` | |
| Gruppi ambigui per titolo | `video_group_titles` | `python -m amazon_search.video.video_group_titles cartella` | |
| Esplorare playlist dei canali | `video_channel_discovery` | `python -m amazon_search.video_channel_discovery cartella [--pages 2] [--seed-video ID]` | |
| Confrontare etichette con riferimento | `video_compare_labels` | `python -m amazon_search.video.video_compare_labels riferimento.csv predizioni.jsonl` | |
| Validare lotti ciechi | `video_ingest_batch` | `python -m amazon_search.video.video_ingest_batch archivio.zip lotto.jsonl risposta.jsonl out.json` | |
| Archivio prove locale | `learning` | `python -m amazon_search.learning import --source f.jsonl --db x.db --dataset-id D --source-name N --source-version V --category C --kind review --period historical` ; poi `extract`, `classify`, `report` | `extract/classify` richiedono `--model` locale |
| Riferimento gold/silver | `refbench` | **nessun comando**: solo libreria (`RefBench(path).add_dataset(...)`) | non verificato in uso reale |
| Catalogo Bright Data (sola lettura) | `brightdata` | `python scripts/brightdata_registry.py` | non verificato (non ho aperto lo script) |
| Interfaccia web locale | `webui/app.py` | `python -m webui.app` -> http://127.0.0.1:5000 | |
| Benchmark su Kaggle | `video_organizer`, `refbench` | non si lancia da qui: `benchmarks/kaggle/bench_dashcam_fototerapia.py`, `bench_smartring.py` girano nel notebook Kaggle con i file in `/kaggle/input` | |
| Mappa video su larga scala (fuori pacchetto) | `video_map.py` (radice, non tracciato) | `python video_map.py search|subs|claims|aggregate|all` | duplica `video_review` |

Non verificato: che i test passino (non li ho eseguiti, come richiesto), `scripts/brightdata_registry.py`, `webui/app.py` oltre alle rotte, il contenuto dei template e dei notebook Kaggle.
