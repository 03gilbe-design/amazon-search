"""Trascrizioni YouTube su Kaggle (CPU, internet on): aggira il 429 dell'IP di casa.
Provato 11/12/2026: 12/14 (i 2 mancanti non hanno sottotitoli). Cambiare IDS, poi:
  kaggle.exe (Python 3.12) kernels push -p <cartella con questo file + kernel-metadata.json> -t 900
  kaggle.exe kernels output cacajuete/<slug> -p out   -> out/risultati.json
"""
import json, os, subprocess, sys, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "youtube-transcript-api", "yt-dlp"], check=False)
IDS = ["n3DS0Emr0KI","FM1A8H9yOpQ","AfihwkwRmy0","RmTFlaetOAs","gBk8qVtJo9g","8V08kDr8x4A",
       "Ip-j63hy4K8","IJd6bYUIqQ4","5IRP3omTX4s","Yullu6s3eC8","QHYshpzhTkM",
       "8-xwK7uM7LY","esliuynTnBA","g-aiN_5GjjE"]
OUT = "/kaggle/working"
res = {}
from youtube_transcript_api import YouTubeTranscriptApi
api = YouTubeTranscriptApi()
for v in IDS:
    r = {"ok": False}
    try:
        t = api.fetch(v, languages=["it", "en", "de"])
        r = {"ok": True, "metodo": "yta", "testo": " ".join(s.text for s in t)}
    except Exception as e:
        r["err_yta"] = str(e)[:200]
        p = subprocess.run([sys.executable, "-m", "yt_dlp", "--skip-download", "--write-auto-subs", "--write-subs",
            "--sub-langs", "it.*,en.*,de.*", "--sub-format", "vtt", "-o", os.path.join(OUT, v),
            "https://www.youtube.com/watch?v=" + v], capture_output=True, text=True)
        r["err_ytdlp"] = (p.stderr or "")[-200:]
        r["ok"] = any(f.startswith(v) and f.endswith(".vtt") for f in os.listdir(OUT))
        if r["ok"]: r["metodo"] = "ytdlp"
    res[v] = r
    print(v, r["ok"], r.get("metodo", r.get("err_yta", ""))[:80], flush=True)
    time.sleep(2)
json.dump(res, open(os.path.join(OUT, "risultati.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("ok:", sum(x["ok"] for x in res.values()), "/", len(IDS))
