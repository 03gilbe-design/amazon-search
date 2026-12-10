"""Rilevanza dei video rispetto a una RICHIESTA specifica (es. "camera posteriore"), basata sul testo. Generico: nessuna regex di prodotto.

Per ogni video si guardano finestre di ~50 parole della trascrizione (con il secondo d'inizio) piu' titolo+descrizione.
Segnali, tutti gratuiti e locali:
  - lessicale: TF-IDF a n-grammi di caratteri (regge plurali, accenti, varianti) tra richiesta e finestra;
  - semantico: SOLO se si passa un `embedder` vero (multilingual-e5, gia' scaricato); con l'embedder a hash non si usa.
I segnali si fondono con RRF (nessun peso da calibrare). Ogni riga porta la PROVA: finestra migliore + secondo (link &t=).
`needs_visual_check` = prova testuale debole o assente: li' vale la pena guardare i fotogrammi (frame_check.py).
"""
import re
import unicodedata

import numpy as np


def _plain(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(s).lower()) if not unicodedata.combining(c))


def windows(item, words=50):
    """[(t_secondi|None, testo)]: finestre di trascrizione + una finestra titolo/descrizione."""
    out = [(None, ((item.get('title') or '') + '. ' + (item.get('description') or '')[:600]).strip())]
    cur, t0 = [], None
    for sg in item.get('segments') or []:
        if t0 is None: t0 = sg.get('t', 0)
        cur += sg['text'].split()
        if len(cur) >= words: out.append((t0, ' '.join(cur))); cur, t0 = [], None
    if cur: out.append((t0, ' '.join(cur)))
    return out


def score_request(meta, request, synonyms=(), embedder=None, strong=.30, weak=.15):
    """meta: id -> {'title','description'?,'segments'?}. Ritorna righe ordinate per rilevanza (la piu' alta per prima)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    ids = sorted(meta); W = {i: windows(meta[i]) for i in ids}
    flat = [(i, t, x) for i in ids for t, x in W[i]]
    q = ' '.join([request, *synonyms])
    vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), sublinear_tf=True, preprocessor=_plain).fit([x for _, _, x in flat] + [q])
    sim = (vec.transform([x for _, _, x in flat]) @ vec.transform([q]).T).toarray().ravel()
    sem = None
    if embedder is not None:
        sem = embedder([x for _, _, x in flat], 'passage') @ embedder([q], 'query').T; sem = np.asarray(sem).ravel()
    rows = {i: {'id': i, 'title': meta[i].get('title', ''), 'lessicale': 0., 'semantico': None, 'evidence': 'nessuna', 't': None, 'excerpt': '', 'has_transcript': bool(meta[i].get('segments'))} for i in ids}
    for k, (i, t, x) in enumerate(flat):
        r = rows[i]
        if sim[k] > r['lessicale']: r.update(lessicale=float(sim[k]), t=t, excerpt=x[:240], evidence='trascrizione' if t is not None else 'titolo/descrizione')
        if sem is not None and (r['semantico'] is None or sem[k] > r['semantico']): r['semantico'] = float(sem[k])
    from amazon_search.video_organizer import rrf
    sig = [np.array([rows[i]['lessicale'] for i in ids])] + ([np.array([rows[i]['semantico'] for i in ids])] if sem is not None else [])
    fused = rrf(*sig)
    for n, i in enumerate(ids):
        r = rows[i]; r['score'] = float(fused[n]); r['evidence'] = r['evidence'] if r['lessicale'] >= weak else 'nessuna'
        r['verdict'] = 'pertinente' if r['lessicale'] >= strong else ('incerto' if r['lessicale'] >= weak or (r['semantico'] or 0) >= .8 else 'non_pertinente')
        r['needs_visual_check'] = r['verdict'] == 'incerto' or (r['verdict'] != 'non_pertinente' and r['evidence'] != 'trascrizione')
    return sorted(rows.values(), key=lambda r: -r['score'])


def demo():
    meta = {'a': {'title': 'Dashcam X100 recensione', 'segments': [{'t': 0, 'text': 'allora iniziamo con la scatola'}, {'t': 95, 'text': 'la camera posteriore di notte registra bene le targhe ' * 3}]},
            'b': {'title': 'Dashcam K55 test notturno', 'segments': [{'t': 10, 'text': 'solo la telecamera anteriore con sensore sony ' * 4}]},
            'c': {'title': 'Ricetta pomodori'}, 'd': {'title': 'Rear camera quality check', 'description': 'camera posteriore'}}
    r = score_request(meta, 'camera posteriore')
    order = [x['id'] for x in r]; assert order[0] in ('a', 'd') and order[-1] == 'c', order
    a = next(x for x in r if x['id'] == 'a'); assert a['t'] is not None and a['evidence'] == 'trascrizione' and a['verdict'] == 'pertinente', a
    assert next(x for x in r if x['id'] == 'c')['verdict'] == 'non_pertinente'
    assert next(x for x in r if x['id'] == 'd')['needs_visual_check']  # prova solo nel titolo: da guardare
    print('relevance self-check: PASS', [(x['id'], round(x['lessicale'], 2), x['verdict']) for x in r])


if __name__ == '__main__': demo()
