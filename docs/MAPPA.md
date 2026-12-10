# Mappa del progetto

![mappa](assets/mappa.jpg)

Il progetto segue la stessa idea del `video_organizer`: **atomi** (dati grezzi) → **gruppi** (atomi di secondo livello) → **relazioni** (confronti, prove, decisioni).

## Il pacchetto `amazon_search/` per livello (vedi la tabella in fondo per le cartelle)
| Livello | Moduli |
|---|---|
| **Atomi: raccogliere** | `searcher`, `brightdata`, `imagecache`, `enrich`, `specs`, `youtube_data`, `video_census`, `cache`, `quota` |
| **Gruppi: organizzare** | `dedup`, `video_organizer`, `video_group_titles`, `video_triage`, `query_suggest`, `montage` |
| **Relazioni: confrontare e decidere** | `scoring`, `evidence_score`, `video_review`, `video_discovery`, `video_compare_labels`, `video_comment_triage`, `video_provenance`, `video_ingest_batch`, `refbench`, `report`, `html_gen`, `render` |
| Orchestrazione | `main`, `__main__`, `pipeline`, `config`, `config_search`, `logger`, `llm`, `night_runner` |

## Il resto del repository
| Cartella | Scopo |
|---|---|
| `amazon_search/` | il programma (si installa e si lancia da qui) |
| `tests/` | test automatici |
| `docs/` | documentazione, guide, politica delle risorse, grafica (`assets/`) |
| `benchmarks/` | script di misura riproducibili (Kaggle) |
| `webui/` | interfaccia web locale |
| `scripts/` | procedure notturne e di manutenzione, generatori di animazioni |
| `tools/` | piccoli comandi di servizio |
| `experiments/` | esperimenti conclusi (non servono per usare il programma) |
| `duplicates_export/` | cartella di lavoro locale dove `tools/export_duplicates.py` scrive l'esportazione dei duplicati: non e' piu' nel repository (ignorata da git) |

## Pulizia del 10/12/2026
Dalla radice sono stati rimossi 8 file di prova o patch una tantum (`diff.txt`, `test.py`, `lazy.py`, `temp.js`, `test.js`, `test_syntax.js`, `patch_ui.py`, `venn_fix.py`) e gli altri 32 file sono stati spostati per scopo. Restano recuperabili dalla cronologia: `git show d5be86c:<nome file>`.

## Tabella dei moduli di `amazon_search/`
Dove stanno: i moduli di area Amazon sono in `amazon_search/amazon/`, quelli di area Video in `amazon_search/video/`; `main`, `__main__`, `config`, `keys`, `cache`, `quota`, `logger`, `llm`, `brightdata`, `refbench`, `video_organizer` e `learning/` restano nella radice del pacchetto (gli ultimi tre non si spostano: li importano i kernel Kaggle). I vecchi nomi (`amazon_search.pipeline`, `python -m amazon_search.report`...) funzionano ancora grazie all'alias in `amazon_search/__init__.py`.
Ricavata da docstring e import (via `ast`) e confrontata a campione con `CODICE_COSA_FA.md` (verificati `enrich`, `render`, `html_gen`, `montage`, `scoring`, `video_organizer`). Area: **Amazon** = ricerca prodotti, **Video** = analisi video YouTube, **Comune** = usato da entrambe o infrastruttura. Livello: raccolta, elaborazione intermedia, approfondimento, controllo qualita'; per i moduli di infrastruttura scrivo "supporto" perche' nessuno dei quattro livelli descrive una cache o un log.

| Modulo | Area | Livello | Cosa fa |
|---|---|---|---|
| `searcher` | Amazon | raccolta | cerca prodotti su Amazon (SerpAPI, poi altre fonti) con cache e controllo quota |
| `specs` | Amazon | raccolta | scheda tecnica per ASIN con cache su disco e fallback Rainforest |
| `imagecache` | Amazon | raccolta | scarica le immagini dei prodotti e le converte in data-URI per HTML autonomo |
| `night_runner` | Amazon | raccolta | batch notturno di ricerche con retry, ripartenza e tetto di budget; usa `render` e `report` |
| `dedup` | Amazon | elaborazione intermedia | trova prodotti rimessi in vendita con altro marchio (hash percettivo delle foto, misure nel titolo) |
| `scoring` | Amazon | elaborazione intermedia | punteggio di aderenza ai criteri, esclusione "junk", categorie e cluster visivo |
| `query_suggest` | Amazon | elaborazione intermedia | varianti di query, deterministiche e con AI |
| `pipeline` | Amazon | elaborazione intermedia | l'unico flusso di ricerca, usato da CLI, `report` e `night_runner` |
| `enrich` | Amazon | approfondimento | arricchisce i dati prodotto da fonti online; la `pipeline` non lo chiama (solo un test importa `text_ok`) |
| `llm` | Amazon | approfondimento | ordina per qualita'/prezzo e scrive un consiglio, con rotazione di chiavi |
| `report` | Amazon | approfondimento | search, specs, immagini, HTML (e PDF) in una chiamata; passa da `pipeline` |
| `html_gen` | Amazon | approfondimento | report HTML mobile-first completo (usato da `main`) |
| `render` | Amazon | approfondimento | mattoni di rendering HTML/SVG generici (usati da `night_runner`) |
| `montage` | Amazon | controllo qualita' | griglia numerata di miniature per classificare a colpo d'occhio, piu' grafici scatter |
| `main` | Comune | elaborazione intermedia | CLI `click` (ricerca, quota, cache, `--video-research`, `--discover-video`) |
| `__main__` | Comune | supporto | entry point `python -m amazon_search`; evita lo shadow di `rich.py` in home |
| `config` | Comune | supporto | carica le chiavi API da `~/.tiktok_keys` e `~/.env` |
| `config_search` | Comune | supporto | costanti di configurazione della ricerca |
| `keys` | Comune | supporto | un solo elenco delle chiavi Groq |
| `cache` | Comune | supporto | cache delle query (ricerche con meno di 1 ora) |
| `quota` | Comune | supporto | contatore dei crediti API, thread-safe, per non superare i piani gratuiti |
| `logger` | Comune | supporto | log delle ricerche per debug e quota |
| `brightdata` | Comune | raccolta | solo lettura: saldo e catalogo Bright Data, politica a spesa zero (non raccoglie dati) |
| `refbench` | Comune | controllo qualita' | riferimento versionato (SQLite append-only) per valutare algoritmi nel tempo |
| `youtube_data` | Video | raccolta | client YouTube Data API v3 in sola lettura con cache e quote prudenti |
| `video_census` | Video | raccolta | censimento video per un insieme fisso di query, classificazione con regex |
| `transcripts` | Video | raccolta | punto unico per le trascrizioni: cache su disco, fonti gratuite in ordine, conteggio costi |
| `video_review` | Video | raccolta | ricerca video, trascrizioni e claim dalle recensioni; usato da `main` e `pipeline` |
| `video_organizer` | Video | elaborazione intermedia | raggruppa i video (embedding, UMAP, HDBSCAN) e dà una priorita'; non si sposta: lo importano i kernel Kaggle |
| `video_pipeline` | Video | elaborazione intermedia | un comando dal nome del prodotto a gruppi e prove |
| `relevance` | Video | elaborazione intermedia | rilevanza dei video rispetto a una richiesta, basata sul testo |
| `video_triage` | Video | elaborazione intermedia | coda di revisione offline dal censimento e dalle prove |
| `video_group_titles` | Video | elaborazione intermedia | raggruppa i video irrisolti per frasi comuni nel titolo |
| `video_provenance` | Video | elaborazione intermedia | esporta da quali query arriva ogni video e riordina la coda |
| `video_discovery` | Video | approfondimento | scopre criteri d'acquisto da trascrizioni con timestamp (usa un LLM) |
| `video_comment_triage` | Video | approfondimento | ispeziona i commenti pubblici di un lotto di video ambigui |
| `frame_check` | Video | controllo qualita' | verifica sui fotogrammi se il video mostra cio' che la richiesta chiede |
| `validation_set` | Video | controllo qualita' | sottoinsieme di video da giudicare a mano, importato in `refbench` come non validato |
| `video_compare_labels` | Video | controllo qualita' | confronta etichette JSONL indipendenti con i temi di riferimento rivisti |
| `video_ingest_batch` | Video | controllo qualita' | valida i lotti di revisione cieca restituiti e li salva come pareri esterni |
| `learning/` (sottopacchetto) | Comune | approfondimento | archivio locale di prove storiche sui prodotti, senza LLM remoti; non si sposta |

Limiti: i livelli sono una mia lettura di docstring e import, non una dichiarazione del codice. Stato "morto" o "non collegato" di ogni modulo: vedi `CODICE_COSA_FA.md` (alcuni moduli citati li' non sono piu' in `amazon_search/`).

## Due generatori HTML: `render` e `html_gen` non si unificano
Letti entrambi (10/12/2026). Non fanno la stessa cosa:
- `amazon/html_gen.py` (1021 righe) costruisce il report completo da un `SearchResult` della `pipeline`: famiglie di duplicati, grafico dei prezzi, sezione video, esclusi, varianti di query, benchmark, montage. Entry point `generate_report`, usato da `main` e dalla web UI.
- `amazon/render.py` (168 righe) e' una libreria di mattoni generici (`Tag`, `Metric`, `Card`, `Section`, `render_html`) senza conoscere `SearchResult`; la logica specifica la passa chi chiama. Lo usa `night_runner`.
Hanno in comune solo l'idea di "card HTML": il codice e i dati di ingresso sono diversi, quindi unificarli cambierebbe l'aspetto dei report. Lasciati separati.

## Trascrizioni: stato del punto unico
`video/transcripts.py` (`TranscriptStore`: cache, fonti gratuite, Supadata solo con `allow_paid=True`) e' gia' usato da `video_review.fetch_transcripts` e da `video_pipeline`. Restano fuori:
- `amazon/enrich.py` (`youtube_transcript`): chiama Supadata direttamente e sempre a pagamento, senza cache; passare da `TranscriptStore` cambierebbe comportamento (di default non pagherebbe) e non ha un test: non toccato.
- `video/video_review.py`: restano `_supadata_transcript`, `_supadata_timestamped`, `_ytdlp_transcript_fallback`, che nessuno chiama piu' (verificato con grep); `_vtt_to_text` e' ancora usato dai test.
