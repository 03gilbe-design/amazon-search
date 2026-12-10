# Mappa del progetto

![mappa](assets/mappa.jpg)

Il progetto segue la stessa idea del `video_organizer`: **atomi** (dati grezzi) → **gruppi** (atomi di secondo livello) → **relazioni** (confronti, prove, decisioni).

## Il pacchetto `amazon_search/` per livello
| Livello | Moduli |
|---|---|
| **Atomi: raccogliere** | `searcher`, `brightdata`, `imagecache`, `enrich`, `spec_parser`, `specs`, `youtube_data`, `video_channel_discovery`, `video_census`, `cache`, `quota` |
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
| `duplicates_export/` | esempio di esportazione di famiglie di duplicati (immagini di prova) |

## Pulizia del 10/12/2026
Dalla radice sono stati rimossi 8 file di prova o patch una tantum (`diff.txt`, `test.py`, `lazy.py`, `temp.js`, `test.js`, `test_syntax.js`, `patch_ui.py`, `venn_fix.py`) e gli altri 32 file sono stati spostati per scopo. Restano recuperabili dalla cronologia: `git show d5be86c:<nome file>`.
