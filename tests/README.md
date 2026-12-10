# tests/

Test di regressione su logica pura (senza API, rete o immagini).

Lancio, dalla radice del repo:

    python -m pytest -q tests

Files: `test_core.py` (nucleo), `test_brightdata.py`, `test_learning.py`, `test_refbench.py`, `test_relevance.py`, `test_transcripts.py`, `test_video_discovery.py`, `test_video_link.py`, `test_video_organizer.py`, `test_video_pipeline.py`, `test_youtube_data.py`: un file per area, nome = modulo testato.
