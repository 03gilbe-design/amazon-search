import glob, json, os, sys, time, collections
import numpy as np
I = os.path.dirname(glob.glob('/kaggle/input/**/ring_meta.json', recursive=True)[0]); sys.path.insert(0, I); import torch; os.environ['VO_DEVICE'] = 'cuda' if torch.cuda.is_available() else 'cpu'
import video_organizer as vo
from sklearn.cluster import HDBSCAN, KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import normalized_mutual_info_score as nmi, adjusted_rand_score as ari
R = json.load(open(I + '/ring_meta.json', encoding='utf-8')); ids = sorted(R); title = [R[i]['title'] for i in ids]
def norm(m): return None if not m else 'RingConn' if m.lower().startswith('ringcon') else m.split()[0]
y = [norm(R[i]['main_model']) for i in ids]; known = [k for k, v in enumerate(y) if v]; res = {'video': len(ids), 'con_modello_noto': len(known)}
t0 = time.perf_counter(); out = vo.organize({i: {'title': R[i]['title']} for i in ids}, None, cache='/kaggle/working/c', min_group=5); res['tempo_s_senza_profilo'] = round(time.perf_counter() - t0, 1)
lab = out['labels']; pk = {r['id']: r['product'] for r in out['rows']}
tk = vo._model(vo.MODEL).tokenizer; codes, brands = vo.discover_products(title, min_df=2, max_df=.35, tokenizer=tk)
res['prodotti_scoperti'] = {'marche': sorted(brands)[:40], 'codici': sorted(codes)[:40]}
known_models = {v.lower() for v in y if v}; found = {b for b in brands | codes if any(m in b or b in m for m in known_models)}
res['scoperta_prodotti'] = {'modelli_noti': sorted(known_models), 'modelli_trovati_come_marca_o_codice': sorted(m for m in known_models if any(m in b or b in m for b in brands | codes)), 'marche_candidate_totali': len(brands)}
hit = [k for k in known if pk[ids[k]] and y[k].lower() in pk[ids[k]]]; res['video_con_prodotto_corretto_nel_titolo'] = {'n': len(hit), 'su_noti': len(known)}
def score(l, tag):
    m = [k for k in known if l[k] >= 0]; res[tag] = {'rumore': round(float((np.array(l) < 0).mean()), 3), 'gruppi': len(set(l) - {-1}), 'NMI_vs_modello': round(float(nmi([y[k] for k in m], [l[k] for k in m])), 3) if len(m) > 5 else None, 'ARI_vs_modello': round(float(ari([y[k] for k in m], [l[k] for k in m])), 3) if len(m) > 5 else None}
score(list(lab), 'gruppi_organizer_embedding_mascherato(UMAP+HDBSCAN)')
E = out['E']; score(list(HDBSCAN(min_cluster_size=5).fit_predict(E)), 'ablazione_HDBSCAN_diretto_su_embedding_non_mascherato')
Em = out['Em']; score(list(HDBSCAN(min_cluster_size=5).fit_predict(Em)), 'ablazione_HDBSCAN_diretto_su_embedding_mascherato')
X = TfidfVectorizer(sublinear_tf=True, ngram_range=(1, 2)).fit_transform(title); score(list(KMeans(max(2, round((len(ids) / 8) ** .5)), n_init=10, random_state=42).fit_predict(X)), 'baseline_V2_like_TFIDF_KMeans')
score(list(KMeans(len(set(m for m in y if m)), n_init=10, random_state=0).fit_predict(E)), 'riferimento_KMeans_k=n_modelli_su_embedding')
json.dump(res, open('/kaggle/working/risultati_ring.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print(json.dumps(res, ensure_ascii=False, indent=1))
