# scripts/

Script di lavoro e sperimentazione, non parte del pacchetto. Si lanciano a mano dalla radice (`python scripts/<nome>.py`); molti scrivono in `~/Downloads` o leggono la cache locale `~/.amazon_search_offline.json`. Alcuni richiedono pacchetti non in `requirements.txt` (datasets, sklearn, playwright, cv2).

**Dataset e catalogo**
- `build_local_dataset.py`: costruisce il dataset locale unificato (pulito, deduplicato, arricchito).
- `export_category_folders.py`: una cartella per categoria con le foto, per controllo visivo.
- `brightdata_registry.py`: aggiorna il registro locale dei provider Bright Data.
- `massive_scraping.py`: scraping massivo di prodotti.
- `check_sqid.py`: prova la connessione al dataset Hugging Face shopping-queries-image.
- `esci_quick_probe.py`, `test_esci.py`, `test_timelines_massive.py`: prove sul dataset pubblico Amazon ESCI.

**Rimozione del rumore / categorie**
- `night_noise_lab.py`, `night_run_all.py`, `hierarchical_noise_tree.py`: laboratorio di rimozione del rumore e orchestratore notturno.
- `self_tune_categorize.py`: tuning di un classificatore di categorie senza LLM.
- `sift_tuning_night_test.py`, `sift_exhaustive_combinations.py`: prove SIFT sulle immagini.
- `test_lightweight.py`, `test_time_comparison.py`: confronti TF-IDF contro IA (nonostante il nome non sono test pytest).

**Video**
- `mappa_lampade_video.py`: mappa riproducibile di video gia' individuati, con trascrizioni e timestamp.

**Grafica e animazioni (HTML/SVG di esempio)**
- `create_agent_15.py`, `create_agent_animations.py`, `create_premium_animations.py`, `create_ultra_animations.py`, `create_svg_complex.py`, `create_svg_gallery.py`, `create_assets.py`, `qa_svg_generator.py`, `check_v3.py`.

**Agenti e ricerca su GitHub (esperimenti)**
- `ai_dev_team_framework.py`, `ai_team_coordinator.py`, `continuous_agent_loop.py`, `github_tree_search.py`, `github_dynamic_search.py`.

**Notte (PowerShell)**
- `blinda.ps1`: impedisce standby/ibernazione durante il job notturno (`-Restore` per ripristinare).
- `run_night.ps1`: orchestratore notturno (blinda, esegue, ripristina).
