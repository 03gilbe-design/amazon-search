# benchmarks/

Contiene solo `kaggle/`, due script di benchmark pensati per girare su Kaggle (percorsi `/kaggle/input` e `/kaggle/working`):

- `bench_dashcam_fototerapia.py`: benchmark su un set di candidati video (`candidates_full.json`); usa `video_organizer` e `refbench.RefBench`, con metriche come Spearman, ARI, silhouette, F1.
- `bench_smartring.py`: benchmark sui metadati di un set "smart ring" (`ring_meta.json`); usa `video_organizer`, HDBSCAN/KMeans, TF-IDF, NMI/ARI.

Non sono lanciabili in locale cosi' come sono: cercano i dati in `/kaggle/input` e importano `video_organizer` / `refbench` per nome, quindi quei moduli non vanno rinominati ne' spostati.
