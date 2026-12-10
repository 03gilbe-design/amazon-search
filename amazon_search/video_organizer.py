"""Organizzatore generalizzato di video (titolo, descrizione, trascrizione) in gruppi utili e priorita'.

Locale e gratuito: embedding multilingue (multilingual-e5-small, MIT), UMAP + HDBSCAN (sklearn), c-TF-IDF, fusione di ranghi (RRF),
selezione diversificata (MMR). Nessuna API, nessun addestramento su etichette umane. Il profilo e' OPZIONALE e compatibile con
`VideoProfile` (queries / topics con pattern e relevance): senza profilo il modulo scopre gruppi e prodotti da solo e non ordina per rilevanza.

Due facce separate: PRODOTTO (marca/modello scoperti per frequenza e forma) e TIPO DI CONTENUTO (embedding con i prodotti mascherati).
Classificazione multilabel con supervisione debole: i pattern del profilo etichettano, un classificatore sugli embedding generalizza
(probabilita' fuori-campione, cross-validation) e il sistema si astiene se non c'e' evidenza. Nessuna soglia imposta sulla dimensione dei gruppi.
"""
import collections, functools, hashlib, os, re, sys, time
from pathlib import Path
import numpy as np

MODEL = 'intfloat/multilingual-e5-small'
CODE = re.compile(r'(?<![\w-])(?=[A-Za-z0-9-]*\d)(?=[A-Za-z0-9-]*[A-Za-z])[A-Za-z0-9][A-Za-z0-9-]+(?![\w-])')
WORD = re.compile(r'(?<!\w)[A-Za-z][A-Za-z0-9]{2,}(?!\w)')


@functools.lru_cache(maxsize=2)
def _model(name):
    sys.modules.setdefault('torchcodec', None)  # il torchcodec di sistema puo' essere rotto; non serve per il testo
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(name, device=os.environ.get('VO_DEVICE', 'cpu'))


def embed(texts, kind='passage', model=MODEL, cache=None, batch=64):
    pre = {'passage': 'passage: ', 'query': 'query: '}[kind] if 'e5' in model else ''
    texts = [pre + t for t in texts]
    path = Path(cache) / (hashlib.sha256((model + '\x00'.join(texts)).encode()).hexdigest()[:24] + '.npy') if cache else None
    if path is not None and path.exists(): return np.load(path)
    E = _model(model).encode(texts, batch_size=batch, normalize_embeddings=True, show_progress_bar=False).astype(np.float32)
    if path is not None: path.parent.mkdir(parents=True, exist_ok=True); np.save(path, E)
    return E


def discover_products(titles, min_df=3, max_df=.15, tokenizer=None):
    """Scopre prodotti dai soli titoli: codici modello (lettere+cifre) e marche (parole sempre maiuscole, mai in minuscolo).
    Con `tokenizer` (quello del modello di embedding) una marca deve spezzarsi in >=2 pezzi: le parole comuni dell'inglese restano un pezzo solo (titoli in Title Case non ingannano piu')."""
    n = len(titles); df, cap, low = collections.Counter(), collections.Counter(), collections.Counter()
    for t in titles:
        seen = set()
        for m in CODE.finditer(t): seen.add(('code', m.group().lower()))
        for m in WORD.finditer(t):
            w = m.group(); k = w.lower(); seen.add(('word', k))
            if w.isupper() or w[0].isupper(): cap[k] += 1
            if w.islower(): low[k] += 1
        df.update(seen)
    codes = {k for (kind, k), c in df.items() if kind == 'code' and min_df <= c <= max_df * n and not re.fullmatch(r'\d+[kpg]|\d+(fps|ch|gb|mp|hz)', k)}
    brands = {k for (kind, k), c in df.items() if kind == 'word' and min_df <= c <= max_df * n and low[k] == 0 and cap[k] >= .9 * c and not CODE.fullmatch(k) and (tokenizer is None or len(tokenizer.tokenize(k)) >= 2)}
    return codes, brands


def product_key(title, codes, brands):
    toks = {m.group().lower() for m in CODE.finditer(title)}; hit = sorted(toks & codes)
    b = sorted({m.group().lower() for m in WORD.finditer(title)} & brands)
    return (b[0] + ' ' if b else '') + hit[0] if hit else (b[0] if b else None)


def mask_products(title, codes, brands):
    drop = codes | brands
    return re.sub(r'\s+', ' ', re.sub(r'(?<![\w-])[\w-]+(?![\w-])', lambda m: ' ' if m.group().lower() in drop else m.group(), title)).strip()


def weak_labels(texts, topics):
    names = list(topics); pats = [re.compile(topics[k]['pattern'], re.I) for k in names]
    return names, np.array([[bool(p.search(t)) for p in pats] for t in texts], dtype=bool)


def multilabel(E, W, min_pos=8, seed=0):
    """Probabilita' fuori-campione (5-fold) per ogni etichetta debole: nessuna etichetta e' prevista sullo stesso dato su cui e' stata appresa."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    P = W.astype(float).copy()
    for j in range(W.shape[1]):
        y = W[:, j]
        if min(y.sum(), (~y).sum()) >= min_pos:
            P[:, j] = cross_val_predict(LogisticRegression(max_iter=400, C=2., class_weight='balanced'), E, y, cv=StratifiedKFold(5, shuffle=True, random_state=seed), method='predict_proba')[:, 1]
    return P


def discover_groups(E, texts, min_size=8, seed=0, n_keywords=6):
    """UMAP -> HDBSCAN (gruppi di forma e numero liberi; -1 = rumore dichiarato) + parole caratteristiche c-TF-IDF."""
    import umap
    from sklearn.cluster import HDBSCAN
    from sklearn.feature_extraction.text import CountVectorizer
    Z = umap.UMAP(n_components=min(10, max(2, len(E) // 4)), n_neighbors=min(15, len(E) - 1), min_dist=0., metric='cosine', random_state=seed).fit_transform(E)
    lab = HDBSCAN(min_cluster_size=min_size).fit_predict(Z); cl = sorted(set(lab) - {-1}); groups = []
    if cl:
        cv = CountVectorizer(ngram_range=(1, 2), stop_words='english', max_df=.6); X = cv.fit_transform([' '.join(t for t, l in zip(texts, lab) if l == c) for c in cl]).toarray().astype(float)
        W = X / np.maximum(X.sum(1, keepdims=True), 1) * np.log(1 + (X.sum() / len(cl)) / np.maximum(X.sum(0), 1)); terms = cv.get_feature_names_out()
        for r, c in enumerate(cl): groups.append({'group': int(c), 'size': int((lab == c).sum()), 'keywords': [str(terms[i]) for i in np.argsort(-W[r])[:n_keywords] if W[r, i] > 0]})
    return lab, groups, Z


def rrf(*scores, k=60):
    """Reciprocal Rank Fusion (Cormack et al. 2009): somma di 1/(k+rango); i punteggi NaN non contribuiscono. Nessun peso da calibrare."""
    out = np.zeros(len(scores[0]))
    for s in scores:
        s = np.asarray(s, float); ok = ~np.isnan(s); r = np.empty(len(s)); r[ok] = (-s[ok]).argsort().argsort() + 1; out[ok] += 1. / (k + r[ok])
    return out


def mmr(E, rel, k, lam=.7):
    """Maximal Marginal Relevance (Carbonell e Goldstein 1998): rilevanza alta e diversita' dai gia' scelti."""
    rel = np.asarray(rel, float); rn = (rel - rel.min()) / (np.ptp(rel) or 1.); cand = list(np.argsort(-rel)); chosen = []
    while cand and len(chosen) < k:
        if not chosen: pick = cand[0]
        else: pick = cand[int(np.argmax(lam * rn[cand] - (1 - lam) * (E[cand] @ E[chosen].T).max(1)))]
        chosen.append(pick); cand.remove(pick)
    return chosen


def chunks(segments, words=60, max_chunks=80):
    text = ' '.join(s['text'] for s in segments).split(); out = [' '.join(text[i:i + words]) for i in range(0, len(text), words)]
    return out[::max(1, len(out) // max_chunks)][:max_chunks]


def organize(meta, profile=None, cache=None, budget=60, seed=0, min_group=8, embedder=embed):
    """meta: id -> {'title','description'(opz.),'segments'(opz., [{'t','text'}])}; profile: dict {intent, queries{lang:[..]}, topics{nome:{pattern,relevance}}} (opz.)."""
    T = {}; tm = lambda name, t0: T.__setitem__(name, round(time.perf_counter() - t0, 3)); ids = sorted(meta); t0 = time.perf_counter()
    title = [meta[i].get('title', '') for i in ids]; text = [(meta[i].get('title', '') + '. ' + (meta[i].get('description') or '')[:400]).strip() for i in ids]
    E = embedder(text, 'passage', cache=cache); tm('embedding_testo', t0); t0 = time.perf_counter()
    tok = _model(MODEL).tokenizer if embedder is embed else None; codes, brands = discover_products(title, max_df=.35, tokenizer=tok); prod = [product_key(t, codes, brands) for t in title]
    masked = [mask_products(t, codes, brands) or t for t in title]; Em = embedder(masked, 'passage', cache=cache) if (codes or brands) else E; tm('prodotti+embedding_mascherato', t0); t0 = time.perf_counter()
    lab, groups, _ = discover_groups(Em, masked, min_group, seed); tm('gruppi', t0); t0 = time.perf_counter()
    scores, P, names, weak = [], None, [], None
    if profile:
        topics = profile['topics']; names, weak = weak_labels(text, topics); P = multilabel(E, weak, seed=seed)
        Q = embedder(list(dict.fromkeys(q for qs in profile['queries'].values() for q in qs)) + [profile['intent']], 'query', cache=cache)
        cand = [j for j, k in enumerate(names) if topics[k]['relevance'] == 'candidate']; bad = [j for j, k in enumerate(names) if topics[k]['relevance'] == 'off_topic']
        s_query = (E @ Q.T).max(1); s_topic = (P[:, cand].max(1) if cand else 0) - (P[:, bad].max(1) if bad else 0)
        scores = [s_query, s_topic, weak[:, cand].any(1).astype(float) if cand else np.zeros(len(ids))]
    tm('profilo+multilabel', t0); t0 = time.perf_counter()
    s_tr = np.full(len(ids), np.nan); n_tr = 0
    if profile:
        for n, i in enumerate(ids):
            sg = meta[i].get('segments')
            if sg:
                C = chunks(sg); s_tr[n] = (embedder(C, 'passage', cache=cache) @ Q.T).max(); n_tr += 1
        if n_tr: scores.append(s_tr)
    tm('trascrizioni', t0)
    prio = rrf(*scores) if scores else np.zeros(len(ids)); order = np.argsort(-prio, kind='stable')
    sel = []; sizes = collections.Counter(int(l) for l in lab if l >= 0); keys = list(sizes) + [-1]
    if scores:
        quota = {g: max(1, round(budget * np.sqrt(sizes[g]) / sum(np.sqrt(v) for v in sizes.values()))) for g in sizes}
        for g in sizes:
            m = np.flatnonzero(lab == g); sel += [(ids[m[j]], int(g), 'diversa') for j in mmr(E[m], prio[m], min(quota[g], len(m)))]
        noise = np.flatnonzero(lab == -1); rng = np.random.default_rng(seed); sel += [(ids[j], -1, 'controllo_falsi_negativi') for j in rng.choice(noise, min(max(3, budget // 10), len(noise)), replace=False)] if len(noise) else []
    rows = [{'id': ids[j], 'title': title[j], 'product': prod[j], 'group': int(lab[j]), 'priority': float(prio[j]), 'rank': r + 1,
             'topics': ';'.join(names[k] for k in range(len(names)) if P[j, k] >= .5), 'abstain_topic': bool(profile and not (P[j] >= .5).any())} for r, j in enumerate(order)]
    rep = {'videos': len(ids), 'gruppi': len(groups), 'rumore': int((lab < 0).sum()), 'gruppo_massimo': max(sizes.values()) if sizes else 0, 'prodotti_scoperti': {'codici': len(codes), 'marche': len(brands)},
           'video_con_prodotto': sum(p is not None for p in prod), 'video_con_trascrizione': n_tr, 'tempi_s': T, 'chiamate_esterne': 0}
    return {'rows': rows, 'groups': groups, 'selection': sel, 'report': rep, 'labels': lab, 'E': E, 'Em': Em, 'P': P, 'topic_names': names}


def main(argv=None):
    """python -m amazon_search.video_organizer meta.json [--profile profilo.json] [--out cartella] [--budget 60]
    meta.json: {id: {"title": ..., "description": ..., "segments": [{"t":0,"text":"..."}]}} (description e segments opzionali)."""
    import argparse, csv, json
    a = argparse.ArgumentParser(); a.add_argument('meta'); a.add_argument('--profile'); a.add_argument('--out', default='organizer_out'); a.add_argument('--budget', type=int, default=60); a.add_argument('--cache', default=None)
    a = a.parse_args(argv); meta = json.load(open(a.meta, encoding='utf-8')); prof = json.load(open(a.profile, encoding='utf-8')) if a.profile else None
    r = organize(meta, prof, cache=a.cache, budget=a.budget); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    with open(out / 'ranking.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(r['rows'][0])); w.writeheader(); w.writerows(r['rows'])
    with open(out / 'selection.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['id', 'group', 'why']); w.writerows(r['selection'])
    json.dump(r['groups'], open(out / 'groups.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1); json.dump(r['report'], open(out / 'report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(r['report'], ensure_ascii=False))


if __name__ == '__main__': main()
