"""Sottoinsieme di video da GIUDICARE A MANO, in formato refbench, importato come set NON VALIDATO.

- Il CSV per l'annotatore ha solo: item_id, source_group, titolo, descrizione, url, label (vuota), nota. NIENTE ranking, punteggi, gruppi o predizioni
  dell'algoritmo: chi giudica non vede cosa pensa il software.
- I strati usati per scegliere gli item (se ce ne sono) restano in un file CHIAVE separato, mai nel CSV.
- Estrazione deterministica (seed + hash), `exclude` toglie id gia' usati altrove (es. un campione cieco): si leggono SOLO gli id, mai le sue annotazioni.
- Importazione: add_dataset/add_items di refbench + define_task('pertinenza','metadata'). Senza annotazioni tutto e' 'unvalidated'; con UN solo umano resta
  'unvalidated' (serve un secondo annotatore o un'aggiudicazione: regola di refbench). Nessuna annotazione viene usata per ottimizzare algoritmi.
"""
import csv
import hashlib
import json
from pathlib import Path

LABELS = ('pertinente', 'non_pertinente', 'dubbio')
COLS = ['item_id', 'source_group', 'titolo', 'descrizione', 'url', 'label', 'nota']


def _h(seed, x): return hashlib.sha256(f'{seed}|{x}'.encode()).hexdigest()


def make_sample(meta, n, seed=0, strata=None, exclude=()):
    """meta: id -> {'title','description'?,'channel'?}. strata: id -> nome (opz.). Ritorna [(item_id, source_group, payload)] e la chiave {id: strato}."""
    ids = sorted(i for i in meta if i not in set(exclude))
    groups = {}
    for i in ids: groups.setdefault((strata or {}).get(i, '_'), []).append(i)
    names = sorted(groups); per, extra = divmod(min(n, len(ids)), len(names)); picked = []
    for k, g in enumerate(names):
        take = per + (1 if k < extra else 0)
        picked += sorted(groups[g], key=lambda i: _h(seed, i))[:take]
    short = n - len(picked)   # strati piu' piccoli della quota: si completa dagli avanzi, sempre in ordine di hash
    if short > 0:
        rest = sorted(set(ids) - set(picked), key=lambda i: _h(seed, i)); picked += rest[:short]
    picked = sorted(picked, key=lambda i: _h(seed + 1, i))   # ordine mescolato: la posizione non rivela lo strato
    items = [(i, meta[i].get('channel') or i, {'text': meta[i].get('title', ''), 'title': meta[i].get('title', ''), 'description': (meta[i].get('description') or '')[:500],
                                              'url': f'https://www.youtube.com/watch?v={i}'}) for i in picked]
    return items, {i: (strata or {}).get(i, '_') for i in picked}


def write_csv(items, path):
    with open(path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f); w.writerow(COLS)
        for i, g, p in items: w.writerow([i, g, p['title'], p['description'], p['url'], '', ''])


def import_set(db_path, dataset_id, csv_path, task='pertinenza', request='', name=None):
    """Importa gli item del CSV in refbench come set non validato. Idempotente. -> {'items','tier':'unvalidated'}."""
    from amazon_search.refbench import RefBench
    rb = RefBench(db_path)
    rb.add_dataset(dataset_id, name or dataset_id, 'video', '1', hashlib.sha256(Path(csv_path).read_bytes()).hexdigest(),
                   f'NON VALIDATO: sottoinsieme da giudicare a mano. Richiesta: {request}. Etichette: {", ".join(LABELS)}')
    rb.define_task(task, 'metadata', f'Il video e\' pertinente alla richiesta "{request}"? (titolo/descrizione bastano)')
    rows = list(csv.DictReader(open(csv_path, encoding='utf-8-sig')))
    n = rb.add_items(dataset_id, [(r['item_id'], r['source_group'], {'text': r['titolo'], 'title': r['titolo'], 'description': r['descrizione'], 'url': r['url']}) for r in rows])
    rb.db.close(); return {'dataset_id': dataset_id, 'items': len(rows), 'nuovi': n, 'tier': 'unvalidated'}


def import_labels(db_path, dataset_id, csv_path, annotator_id, task='pertinenza', kind='human'):
    """Importa le etichette compilate dall'utente (colonna label). Scarta etichette fuori vocabolario. Non crea gold: un solo umano = unvalidated."""
    from amazon_search.refbench import RefBench
    rb = RefBench(db_path); rb.add_annotator(annotator_id, kind)
    rows = [(r['item_id'], r['label'].strip(), None, r['nota'], []) for r in csv.DictReader(open(csv_path, encoding='utf-8-sig')) if r['label'].strip() in LABELS]
    if not rows: return {'importate': 0, 'nota': 'nessuna etichetta valida nel CSV'}
    b = rb.add_batch(task, annotator_id, protocol='validation_set v1', saw_predictions=False, annotated_at=None)
    n = rb.add_annotations(b, dataset_id, rows); rb.db.close(); return {'importate': n}


def demo():
    import tempfile
    meta = {f'v{k:02d}': {'title': f'video {k}', 'channel': f'c{k % 3}'} for k in range(30)}
    strata = {i: ('alto' if int(i[1:]) < 10 else 'basso') for i in meta}
    a, key = make_sample(meta, 10, seed=1, strata=strata, exclude=['v00']); b, _ = make_sample(meta, 10, seed=1, strata=strata, exclude=['v00'])
    assert [x[0] for x in a] == [x[0] for x in b] and len(a) == 10 and 'v00' not in key        # deterministico, rispetta exclude
    assert sum(v == 'alto' for v in key.values()) == 5                                          # quota per strato
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:  # Windows: sqlite tiene il file aperto
        p = Path(d) / 's.csv'; write_csv(a, p); head = open(p, encoding='utf-8-sig').readline().strip().split(',')
        assert head == COLS and not {'rank', 'score', 'group', 'priority'} & set(head)         # nessuna predizione nel CSV
        r = import_set(Path(d) / 'rb.db', 'ds', p, request='x'); assert r['nuovi'] == 10 and r['tier'] == 'unvalidated'
        assert import_set(Path(d) / 'rb.db', 'ds', p)['nuovi'] == 0                             # idempotente
        rows = list(csv.reader(open(p, encoding='utf-8-sig')));
        for k, row in enumerate(rows[1:4]): row[5] = ('pertinente', 'dubbio', 'x_non_valida')[k]
        with open(p, 'w', newline='', encoding='utf-8-sig') as f: csv.writer(f).writerows(rows)
        assert import_labels(Path(d) / 'rb.db', 'ds', p, 'umano1')['importate'] == 2           # la terza e' fuori vocabolario
        from amazon_search.refbench import RefBench
        rb = RefBench(Path(d) / 'rb.db'); sid = rb.snapshot('ds', 'pertinenza'); t = {r['tier'] for r in rb.rows('SELECT tier FROM ref_snapshot_item WHERE snapshot_id=?', sid)}
        rb.db.close(); assert t == {'unvalidated'}, t                                                          # un umano solo: mai silver/gold
    print('validation_set self-check: PASS')


if __name__ == '__main__': demo()
