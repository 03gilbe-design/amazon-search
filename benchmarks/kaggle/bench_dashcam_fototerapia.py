import csv, glob, io, json, os, sys, time, zipfile, collections
import glob as _g; I=os.path.dirname(_g.glob('/kaggle/input/**/candidates_full.json', recursive=True)[0]); sys.path[:0] = [I]; import torch; os.environ['VO_DEVICE']='cuda' if torch.cuda.is_available() else 'cpu'
import numpy as np, psutil
from scipy.stats import spearmanr
from sklearn.metrics import adjusted_rand_score, silhouette_score, f1_score
import video_organizer as vo
from refbench import RefBench
B = '/kaggle/working'; C = B + '/cache'; res = {}
def peak():
    import resource; return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
# ---------------- DASHCAM (solo titoli, poi con trascrizioni)
full = json.load(open(I+'/candidates_full.json', encoding='utf-8')); meta = {k: {'title': v['title']} for k, v in full.items()}
prof = json.load(open(I+'/profilo_dashcam.json', encoding='utf-8'))
t0 = time.perf_counter(); r = vo.organize(meta, prof, cache=C, seed=0); tt = round(time.perf_counter() - t0, 1); r1 = vo.organize(meta, prof, cache=C, seed=1)
ids = [x['id'] for x in sorted(r['rows'], key=lambda x: x['id'])]; lab0 = dict(zip(sorted(meta), r['labels'])); lab1 = dict(zip(sorted(meta), r1['labels']))
both = [i for i in meta if lab0[i] >= 0 and lab1[i] >= 0]; idx = {i: n for n, i in enumerate(sorted(meta))}
v2 = {x['id']: x for x in csv.DictReader(open(I+'/esp1_V2.csv', encoding='utf-8-sig'))}
nz = np.array([lab0[i] >= 0 for i in sorted(meta)]); Em = r['Em']
sil_new = float(silhouette_score(Em[nz], r['labels'][nz], metric='cosine')); v2l = np.array([int(v2[i]['cluster']) for i in sorted(meta)]); sil_v2 = float(silhouette_score(Em, v2l, metric='cosine'))
size = collections.Counter(int(l) for l in r['labels'] if l >= 0)
hy = np.array([float(v2[i]['score_hybrid']) for i in sorted(meta)]); pr = np.array([x['priority'] for x in sorted(r['rows'], key=lambda x: x['id'])])
k = len(meta) // 10; top = lambda a: set(np.argsort(-a, kind='stable')[:k])
res['dashcam_titoli'] = {'tempo_s_totale': tt, 'RAM_picco_MB': peak(), 'report': r['report'], 'quota_gruppo_max': round(max(size.values()) / len(meta), 3), 'quota_rumore': round(float((r['labels'] < 0).mean()), 3),
    'stabilita_ARI_tra_2_seed(non rumore)': round(float(adjusted_rand_score([lab0[i] for i in both], [lab1[i] for i in both])), 3), 'silhouette_stesso_spazio': {'nuovo(non-rumore)': round(sil_new, 3), 'V2_k13': round(sil_v2, 3)},
    'Spearman_priorita_vs_V2_ibrido': round(float(spearmanr(pr, hy)[0]), 3), 'sovrapposizione_top10%_vs_V2': round(len(top(pr) & top(hy)) / k, 3),
    'gruppi_top8': sorted(r['groups'], key=lambda g: -g['size'])[:8], 'top10_titoli': [x['title'][:80] for x in r['rows'][:10]], 'selezione_diversa_prime8': [(i, full[i]['title'][:70]) for i, g, t in r['selection'][:8]]}
segs = json.load(open(I+'/segments_all.json', encoding='utf-8'))
mt = {k: ({**v, 'segments': segs[k]} if k in segs else v) for k, v in meta.items()}; t0 = time.perf_counter(); rt = vo.organize(mt, prof, cache=C, seed=0); ttt = round(time.perf_counter() - t0, 1)
p2 = np.array([x['priority'] for x in sorted(rt['rows'], key=lambda x: x['id'])]); covered = np.array([i in segs for i in sorted(meta)])
json.dump(res, open(B + '/parziale.json', 'w', encoding='utf-8'), ensure_ascii=False, default=str); print('PARZIALE dashcam_titoli ok', flush=True)
res['dashcam_con_trascrizioni'] = {'tempo_s': ttt, 'video_con_trascrizione': int(covered.sum()), 'Spearman_vs_solo_titoli': round(float(spearmanr(p2, pr)[0]), 3), 'top10%_condivisi': round(len(top(p2) & top(pr)) / k, 3),
    'di_cui_video_con_trascrizione_nel_top10%': [int(covered[list(top(pr))].sum()), int(covered[list(top(p2))].sum())]}
class Shim:
    def __init__(self, d): self.d = d
    def read(self, n): return open(self.d + '/' + n, 'rb').read()
# ---------------- FOTOTERAPIA (titolo + descrizione): confronto con V3 (AI, non validato) su split di sviluppo e holdout una volta sola
zc = Shim(I+'/v36'); zv = Shim(I+'/v3')
md = json.loads(zc.read('metadata.json')); mf = {k: {'title': v.get('snippet', {}).get('title', ''), 'description': v.get('snippet', {}).get('description', '')} for k, v in md.items()}
pf = {'intent': 'valutare lampade di fototerapia (luce bianca SAD, luce rossa e infrarosso vicino): test con lux, distanza ed esperienza', 'queries': {'en': ['light therapy lamp review lux test', 'red light therapy panel near infrared test', 'SAD lamp 10000 lux review'], 'it': ['lampada fototerapia recensione lux', 'luce rossa infrarossi test']},
      'topics': {'bianca': {'pattern': r'\bsad\b|seasonal|10[ ,.]?000 ?lux|light therapy lamp|bright light|happy ?light|lampada.*(luce|fototerapia)|full[- ]spectrum', 'relevance': 'candidate'},
                 'rossa': {'pattern': r'red light|near[- ]infrared|\bnir\b|photobiomodulation|infraross|luce rossa|rotlicht', 'relevance': 'candidate'},
                 'sveglia': {'pattern': r'wake[- ]?up light|sunrise alarm|sveglia', 'relevance': 'alternative'}, 'fuori': {'pattern': r'tanning|solarium|nail lamp|laser hair', 'relevance': 'off_topic'}}}
v3 = {x['id']: x for x in (json.loads(l) for l in zv.read('classificazione_lotti_01_50.jsonl').splitlines() if l.strip())}; hold = list(csv.DictReader(io.StringIO(zc.read('holdout_video_revisionato.csv').decode('utf-8-sig'))))
use = {i: mf[i] for i in mf if i in v3 or i in {h['id'] for h in hold}}; t0 = time.perf_counter(); rf = vo.organize(use, pf, cache=C, seed=0); tf_ = round(time.perf_counter() - t0, 1)
idl = sorted(use); P = dict(zip(idl, rf['P'])); names = rf['topic_names']; W = dict(zip(idl, vo.weak_labels([(use[i]['title'] + '. ' + (use[i].get('description') or '')[:400]).strip() for i in idl], pf['topics'])[1]))
def theme(p, thr=.5):
    b, r_ = p[names.index('bianca')], p[names.index('rossa')]; return 'bianca' if b >= thr and b >= r_ else 'rossa' if r_ >= thr else 'altro'
MAP = {'luce_bianca': 'bianca', 'luce_rossa_NIR': 'rossa'}; rb = RefBench(':memory:'); ref = {i: MAP.get(v3[i]['tema'], 'altro') for i in v3}
dev = [i for i in v3 if i in use and rb.split_of('fototerapia_yt', md.get(i, {}).get('snippet', {}).get('channelId') or 'ch?' + i) == 'dev']
f1 = lambda pred: round(float(f1_score([ref[i] for i in dev], [pred[i] for i in dev], average='macro', zero_division=0)), 3)
regex = {i: ('bianca' if W[i][0] and not W[i][1] else 'rossa' if W[i][1] and not W[i][0] else 'altro') for i in idl}; clf = {i: theme(P[i]) for i in idl}
res['fototerapia'] = {'video': len(use), 'tempo_s': tf_, 'gruppi': rf['report']['gruppi'], 'rumore': rf['report']['rumore'], 'gruppo_max': rf['report']['gruppo_massimo'], 'dev_n': len(dev), 'macroF1_vs_V3(AI,non validato)_su_dev': {'regole_equivalenti_V2': f1(regex), 'multilabel_embedding': f1(clf)},
    'astensione_tema(nessun tema >=0.5)': round(float(np.mean([r_['abstain_topic'] for r_ in rf['rows']])), 3)}
hid = [h['id'] for h in hold]; hl = {h['id']: h['etichetta'] for h in hold}; ac = lambda pred: round(float(np.mean([pred[i] == hl[i] for i in hid])), 3)
res['fototerapia']['holdout24_accuratezza_vs_revisore(=GPT cieco, kappa 1)'] = {'regole_equivalenti_V2': ac(regex), 'multilabel_embedding': ac(clf), 'n': len(hid), 'errori_multilabel': [(i, hl[i], clf[i]) for i in hid if clf[i] != hl[i]]}
json.dump(res, open(B + '/risultati_bench.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str); print(json.dumps(res, ensure_ascii=False, indent=1, default=str)[:9000])
