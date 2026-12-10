"""UN comando dal nome del prodotto ai gruppi e alle prove, gratis e senza AI obbligatoria.

    python -m amazon_search.video.video_pipeline "nome prodotto" --out cartella [--request "camera posteriore"] [--meta meta.json]

Passi: varianti della query -> raccolta video -> trascrizioni (cache, fonti gratuite) -> gruppi (video_organizer) -> rilevanza per la richiesta
-> prove con citazione (learning) -> verifica su fotogrammi (opzionale) -> sottoinsieme da giudicare a mano (opzionale) -> riepilogo.md.
Nessun passo e' cablato su un prodotto. Cosa manca (chiave YouTube, modello e5, Tesseract, modello locale) viene detto e si prosegue in modalita' gratuita.
`--meta` salta la raccolta: JSON {id: {title, description?, segments?}} (accetta anche il formato {id: {snippet: {title, description}}}).
"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np

SUFFIXES = ('', ' review', ' recensione', ' test', ' problems', ' vs', ' opinioni')   # varianti generiche IT/EN, nessun prodotto cablato


def query_variants(product, request='', limit=7):
    qs = [(product + s).strip() for s in SUFFIXES]
    if request: qs.insert(1, f'{product} {request}'.strip())
    return list(dict.fromkeys(qs))[:limit]


def load_meta(path):
    raw = json.load(open(path, encoding='utf-8-sig')); out = {}
    for i, v in raw.items():
        sn = v.get('snippet', v)
        out[i] = {'title': sn.get('title', ''), 'description': sn.get('description', '') or '', 'channel': sn.get('channelTitle') or v.get('channel', ''), **({'segments': v['segments']} if v.get('segments') else {})}
    return out


def have_youtube_key():
    if os.environ.get('YOUTUBE_API_KEY'): return True
    try:
        from amazon_search.video.youtube_data import credential
        credential(); return True
    except Exception: return False


def collect(product, request, out, max_videos, say):
    from amazon_search.video import video_review
    if have_youtube_key(): say('Chiave YouTube trovata: uso la YouTube Data API (cache locale, tetti di quota).')
    else: say('ATTENZIONE chiave YouTube NON trovata (imposta YOUTUBE_API_KEY, oppure passa --meta file.json). Uso la ricerca gratuita con yt-dlp: solo id, canale e titolo, senza descrizioni.')
    v = video_review.search_videos(query_variants(product, request), str(out), target=max_videos, per_query=max(5, min(20, max_videos // 3 + 1)))
    return {i: {'title': x.get('title', ''), 'description': x.get('description', ''), 'channel': x.get('channel', '')} for i, x in v.items()}


def hash_embed(texts, kind='passage', cache=None, dim=384):
    """Embedding di ripiego senza modello: parole e coppie di parole in un sacco a hash. Meno bravo di e5 (non capisce i sinonimi), ma sempre disponibile."""
    import hashlib
    E = np.zeros((len(texts), dim), np.float32)
    for r, t in enumerate(texts):
        w = [x for x in ''.join(c.lower() if c.isalnum() else ' ' for c in t).split()]
        for g in w + [a + '_' + b for a, b in zip(w, w[1:])]: E[r, int(hashlib.md5(g.encode()).hexdigest(), 16) % dim] += 1
    return E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-9)


def pick_embedder(mode, say):
    """-> (embedder, is_semantic). e5 solo se gia' nella cache locale: mai download di modelli grossi."""
    from amazon_search import video_organizer as vo
    cached = any((Path(os.environ.get('HF_HOME', Path.home() / '.cache' / 'huggingface')) / 'hub').glob('models--intfloat--multilingual-e5-small'))
    if mode in ('auto', 'e5') and cached:
        try:
            vo._model(vo.MODEL); say('Embedding: multilingual-e5-small (locale, gia\' scaricato).'); return vo.embed, True
        except Exception as e: say(f'e5 non caricabile ({type(e).__name__}): uso l\'embedding a hash.')
    elif mode == 'e5': say('e5 richiesto ma non e\' nella cache locale (470 MB: non lo scarico io): uso l\'embedding a hash.')
    else: say('Embedding: ripiego a hash (nessun modello). Per risultati migliori scarica multilingual-e5-small (vedi docs/VIDEO_ORGANIZER.md).')
    return hash_embed, False


def run(product, out, meta_path=None, request='', synonyms=(), max_videos=30, n_transcripts=10, subs_dir=None, embedder='auto', frames=0, vision=False,
        evidence_db=None, llm_model=None, validation=0, say=print):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); log = []; S = lambda m: (log.append(m), say(m))
    # 1-2. raccolta
    if meta_path: meta = load_meta(meta_path); S(f'Metadati locali: {len(meta)} video da {meta_path} (raccolta saltata).')
    else: meta = collect(product, request, out, max_videos, S)
    if not meta:
        S('ERRORE nessun video raccolto. Cosa fare: (1) imposta YOUTUBE_API_KEY, oppure (2) installa yt-dlp, oppure (3) passa --meta con i metadati gia\' raccolti.')
        (out / 'riepilogo.md').write_text('# Nessun video\n\n' + '\n'.join(f'- {m}' for m in log), encoding='utf-8'); return None
    # 3. trascrizioni
    from amazon_search.video.transcripts import TranscriptStore
    store = TranscriptStore(out / 'cache_trascrizioni', subs_dir=subs_dir); S('Fonti trascrizioni: ' + ', '.join(k for k, v in store.capabilities().items() if v) + '.')
    if not store.capabilities()['ytdlp'] and not subs_dir: S('yt-dlp non installato e nessuna --subs-dir: niente trascrizioni, si lavora su titolo e descrizione.')
    for i in list(meta)[:n_transcripts]:
        if 'segments' not in meta[i]:
            t = store.get(i)
            if t['segments']: meta[i]['segments'] = t['segments']
    S(store.cost_report() + '.')
    json.dump(meta, open(out / 'meta.json', 'w', encoding='utf-8'), ensure_ascii=False)
    # 4. gruppi
    emb, semantic = pick_embedder(embedder, S); res = None
    if len(meta) >= 12:
        from amazon_search import video_organizer as vo
        res = vo.organize(meta, None, cache=str(out / 'cache_embedding') if semantic else None, min_group=max(3, len(meta) // 12), embedder=emb)
        with open(out / 'ranking.csv', 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=list(res['rows'][0])); w.writeheader(); w.writerows(res['rows'])
        json.dump(res['groups'], open(out / 'groups.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        S(f"Gruppi: {res['report']['gruppi']} (rumore dichiarato: {res['report']['rumore']} video su {res['report']['videos']}).")
    else: S(f'Solo {len(meta)} video: troppo pochi per raggruppare (minimo 12). Salto i gruppi.')
    # 5. rilevanza + prove
    rel = None
    if request:
        from amazon_search.video.relevance import score_request
        rel = score_request(meta, request, synonyms, embedder=emb if semantic else None)
        with open(out / 'rilevanza.csv', 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f); w.writerow(['rango', 'id', 'titolo', 'verdetto', 'lessicale', 'semantico', 'prova_da', 'secondo', 'link', 'estratto', 'da_guardare_nei_frame'])
            for k, r in enumerate(rel, 1):
                w.writerow([k, r['id'], r['title'], r['verdict'], round(r['lessicale'], 3), '' if r['semantico'] is None else round(r['semantico'], 3), r['evidence'], '' if r['t'] is None else int(r['t']),
                            f"https://youtu.be/{r['id']}?t={int(r['t'])}s" if r['t'] is not None else f"https://youtu.be/{r['id']}", r['excerpt'], int(r['needs_visual_check'])])
        S(f"Rilevanza per '{request}': " + ', '.join(f'{v} {sum(r["verdict"] == v for r in rel)}' for v in ('pertinente', 'incerto', 'non_pertinente')) + f" ({'testo+semantica' if semantic else 'solo testo (lessicale)'}).")
        if evidence_db:
            from amazon_search.learning.video_link import record_video_evidence
            ev = record_video_evidence(evidence_db, request, meta, rel, out_csv=str(out / 'evidenze.csv'), model=llm_model, synonyms=synonyms)
            S(f"Prove con citazione: {ev['claims']} da {ev['finestre']} finestre (estrattore: {ev['estrattore']}). " + ev['note'])
        else: S('Archivio prove non richiesto (--evidence-db): passo saltato.')
        if frames:
            from amazon_search.video import frame_check
            todo = {r['id']: [r['t'] if r['t'] is not None else 30, (r['t'] or 30) + 20] for r in rel if r['needs_visual_check']}
            todo = dict(list(todo.items())[:frames])
            if todo:
                fr = frame_check.check_ids(todo, request, str(out / 'frames'), synonyms, vision)
                json.dump({k: {kk: vv for kk, vv in v.items() if kk != 'frames'} | {'frames': [{'t': f['t'], 'ocr': f['ocr'], 'vision': f['vision']} for f in v['frames']]} for k, v in fr.items()},
                          open(out / 'frames.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                S('Frame: ' + ', '.join(f"{k}={v['mode']}" for k, v in fr.items()) + '. ' + ' '.join(sorted({v['note'] for v in fr.values() if v['note']})))
            else: S('Frame: nessun video da controllare.')
    elif evidence_db or frames: S('--evidence-db e --frames servono con --request: passi saltati.')
    # 6. sottoinsieme da giudicare
    if validation:
        from amazon_search.video import validation_set as vs
        strata = {r['id']: r['verdict'] for r in rel} if rel else None
        items, key = vs.make_sample(meta, validation, seed=0, strata=strata)
        vs.write_csv(items, out / 'DA_GIUDICARE.csv'); json.dump(key, open(out / 'CHIAVE_CAMPIONAMENTO_NON_APRIRE.json', 'w', encoding='utf-8'), indent=1)
        r = vs.import_set(out / 'refbench.db', 'val_' + __import__('hashlib').sha256(product.encode()).hexdigest()[:8], out / 'DA_GIUDICARE.csv', request=request or product)
        S(f"Da giudicare a mano: {r['items']} video in DA_GIUDICARE.csv (set refbench non validato, nessun ranking nel CSV).")
    (out / 'riepilogo.md').write_text(f'# {product}\n\n' + '\n'.join(f'- {m}' for m in log) + '\n', encoding='utf-8')
    return {'meta': meta, 'organize': res, 'relevance': rel, 'log': log}


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0]); a.add_argument('product'); a.add_argument('--out', required=True); a.add_argument('--meta')
    a.add_argument('--request', default=''); a.add_argument('--synonyms', default=''); a.add_argument('--max-videos', type=int, default=30); a.add_argument('--transcripts', type=int, default=10)
    a.add_argument('--subs-dir'); a.add_argument('--embedder', choices=('auto', 'e5', 'hash'), default='auto'); a.add_argument('--frames', type=int, default=0); a.add_argument('--vision', action='store_true')
    a.add_argument('--evidence-db'); a.add_argument('--llm-model'); a.add_argument('--validation', type=int, default=0)
    x = a.parse_args(argv)
    r = run(x.product, x.out, x.meta, x.request, [s for s in x.synonyms.split(',') if s], x.max_videos, x.transcripts, x.subs_dir, x.embedder, x.frames, x.vision, x.evidence_db, x.llm_model, x.validation)
    return 0 if r else 2


if __name__ == '__main__': sys.exit(main())
