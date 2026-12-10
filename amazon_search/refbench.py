"""refbench: riferimento versionato per valutare e confrontare algoritmi nel tempo.

Dipendenze: stdlib + numpy + scikit-learn; `krippendorff` opzionale. Le tabelle sono tutte `ref_*`, quindi lo schema si applica
anche al database centrale senza toccare le tabelle esistenti. Generico: nessun riferimento a una categoria di prodotto.

Regole di fondo (vedi METODI_E_REGOLE.md):
 - dati grezzi immutabili; annotazioni, snapshot e predizioni solo in aggiunta (trigger SQL);
 - GOLD solo con aggiudicazione di un umano E un'evidenza ADEGUATA AL COMPITO (ref_task.evidence_policy: 'metadata' = il compito si decide su titolo/descrizione, nessuna citazione richiesta;
   'text_support' = citazione identica (1) o parafrasi confermata (3); 'visual'/'measurement' = evidenza non testuale confermata da un umano (4)); l'accordo tra AI non promuove mai a gold;
 - SILVER: >=2 umani concordi, oppure 1 umano + 1 AI concordi, oppure >=2 AI di famiglie indipendenti concordi;
 - tutto il resto (un solo AI, AI della stessa famiglia, annotatore non identificato, regole) = UNVALIDATED; disaccordo = CONTESTED;
 - annotazioni fatte vedendo le predizioni di un algoritmo (saw_predictions) non contano per i tier;
 - split dev/test deterministico per GRUPPO di fonte (video derivati dalla stessa prova restano insieme); letture del test registrate.
"""
import collections, hashlib, json, sqlite3, time
import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS ref_dataset(dataset_id TEXT PRIMARY KEY, name TEXT, domain TEXT, version TEXT, source_sha256 TEXT, description TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS ref_item(dataset_id TEXT, item_id TEXT, source_group TEXT, payload_json TEXT, content_sha256 TEXT, split TEXT CHECK(split IN ('dev','test')), created_at TEXT, PRIMARY KEY(dataset_id,item_id));
CREATE TABLE IF NOT EXISTS ref_annotator(annotator_id TEXT PRIMARY KEY, kind TEXT CHECK(kind IN ('human','ai','rule','unspecified')), independence_group TEXT, model_version TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS ref_batch(batch_id INTEGER PRIMARY KEY, task TEXT, annotator_id TEXT, protocol_sha256 TEXT, saw_predictions INTEGER DEFAULT 0, annotated_at TEXT, notes TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS ref_annotation(ann_id INTEGER PRIMARY KEY, dataset_id TEXT, item_id TEXT, task TEXT, annotator_id TEXT, batch_id INTEGER, label TEXT, confidence REAL, rationale TEXT, evidence_ids TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS ref_evidence(evidence_id INTEGER PRIMARY KEY, dataset_id TEXT, item_id TEXT, kind TEXT, locator TEXT, excerpt TEXT, verified INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS ref_disagreement(dataset_id TEXT, item_id TEXT, task TEXT, labels_json TEXT, reason TEXT, status TEXT, created_at TEXT, PRIMARY KEY(dataset_id,item_id,task));
CREATE TABLE IF NOT EXISTS ref_adjudication(adj_id INTEGER PRIMARY KEY, dataset_id TEXT, item_id TEXT, task TEXT, final_label TEXT, adjudicator_id TEXT, rationale TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS ref_snapshot(snapshot_id INTEGER PRIMARY KEY, dataset_id TEXT, task TEXT, version INTEGER, manifest_sha256 TEXT, n_items INTEGER, tiers_json TEXT, notes TEXT, created_at TEXT, UNIQUE(dataset_id,task,version));
CREATE TABLE IF NOT EXISTS ref_snapshot_item(snapshot_id INTEGER, item_id TEXT, label TEXT, tier TEXT CHECK(tier IN ('gold','silver','unvalidated','contested')), split TEXT, reason TEXT, PRIMARY KEY(snapshot_id,item_id));
CREATE TABLE IF NOT EXISTS ref_run(run_id INTEGER PRIMARY KEY, algorithm_id TEXT, algo_version TEXT, code_sha256 TEXT, params_json TEXT, dataset_id TEXT, task TEXT, who TEXT, note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS ref_prediction(run_id INTEGER, item_id TEXT, label TEXT, score REAL, PRIMARY KEY(run_id,item_id));
CREATE TABLE IF NOT EXISTS ref_evaluation(eval_id INTEGER PRIMARY KEY, run_id INTEGER, snapshot_id INTEGER, split TEXT, tier_min TEXT, metrics_json TEXT, flags_json TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS ref_task(task TEXT PRIMARY KEY, evidence_policy TEXT CHECK(evidence_policy IN ('metadata','text_support','visual','measurement')), description TEXT);
CREATE TABLE IF NOT EXISTS ref_run_domain(run_id INTEGER, item_id TEXT, PRIMARY KEY(run_id,item_id));
CREATE TABLE IF NOT EXISTS ref_access_log(id INTEGER PRIMARY KEY, who TEXT, action TEXT, dataset_id TEXT, split TEXT, n_items INTEGER, purpose TEXT, created_at TEXT);
CREATE TRIGGER IF NOT EXISTS ref_item_u BEFORE UPDATE ON ref_item BEGIN SELECT RAISE(ABORT,'ref_item: dati grezzi immutabili'); END;
CREATE TRIGGER IF NOT EXISTS ref_item_d BEFORE DELETE ON ref_item BEGIN SELECT RAISE(ABORT,'ref_item: dati grezzi immutabili'); END;
CREATE TRIGGER IF NOT EXISTS ref_ann_u BEFORE UPDATE ON ref_annotation BEGIN SELECT RAISE(ABORT,'ref_annotation: solo aggiunte'); END;
CREATE TRIGGER IF NOT EXISTS ref_ann_d BEFORE DELETE ON ref_annotation BEGIN SELECT RAISE(ABORT,'ref_annotation: solo aggiunte'); END;
CREATE TRIGGER IF NOT EXISTS ref_snap_u BEFORE UPDATE ON ref_snapshot_item BEGIN SELECT RAISE(ABORT,'snapshot immutabile'); END;
CREATE TRIGGER IF NOT EXISTS ref_snap_d BEFORE DELETE ON ref_snapshot_item BEGIN SELECT RAISE(ABORT,'snapshot immutabile'); END;
CREATE TRIGGER IF NOT EXISTS ref_pred_u BEFORE UPDATE ON ref_prediction BEGIN SELECT RAISE(ABORT,'predizioni immutabili'); END;
CREATE TRIGGER IF NOT EXISTS ref_pred_d BEFORE DELETE ON ref_prediction BEGIN SELECT RAISE(ABORT,'predizioni immutabili'); END;
"""
TIER_RANK = {'contested': -1, 'unvalidated': 0, 'silver': 1, 'gold': 2}
now = lambda: time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime())
sha = lambda x: hashlib.sha256(x if isinstance(x, bytes) else str(x).encode('utf-8')).hexdigest()
def norm(t): return ' '.join(''.join(c.lower() if c.isalnum() else ' ' for c in str(t)).split())


class RefBench:
    def __init__(self, path, test_pct=30):
        self.db = sqlite3.connect(path); self.db.row_factory = sqlite3.Row; self.db.executescript(SCHEMA); self.test_pct = test_pct

    def q(self, sql, *a): return self.db.execute(sql, a)
    def rows(self, sql, *a): return [dict(r) for r in self.q(sql, *a)]

    # ---- dati grezzi -------------------------------------------------------------------------------------------
    def add_dataset(self, dataset_id, name, domain, version='1', source_sha256='', description=''):
        self.q('INSERT OR IGNORE INTO ref_dataset VALUES (?,?,?,?,?,?,?)', dataset_id, name, domain, version, source_sha256, description, now()); self.db.commit()

    def split_of(self, dataset_id, group):
        return 'test' if int(sha(f'{dataset_id}|{group}')[:8], 16) % 100 < self.test_pct else 'dev'

    def add_items(self, dataset_id, items):
        """items: (item_id, source_group, payload dict). payload['text'] e' usato per i controlli sui duplicati."""
        n = 0
        for iid, grp, payload in items:
            p = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            n += self.q('INSERT OR IGNORE INTO ref_item VALUES (?,?,?,?,?,?,?)', dataset_id, str(iid), str(grp), p, sha(p), self.split_of(dataset_id, grp), now()).rowcount
        self.db.commit(); return n

    # ---- annotatori, annotazioni, evidenze ------------------------------------------------------------------------
    def add_annotator(self, annotator_id, kind, independence_group=None, model_version='', notes=''):
        self.q('INSERT OR IGNORE INTO ref_annotator VALUES (?,?,?,?,?)', annotator_id, kind, independence_group or annotator_id, model_version, notes); self.db.commit()

    def add_batch(self, task, annotator_id, protocol='', saw_predictions=False, annotated_at=None, notes=''):
        c = self.q('INSERT INTO ref_batch(task,annotator_id,protocol_sha256,saw_predictions,annotated_at,notes,created_at) VALUES (?,?,?,?,?,?,?)',
                   task, annotator_id, sha(protocol), int(saw_predictions), annotated_at, notes, now()); self.db.commit(); return c.lastrowid

    def add_annotations(self, batch_id, dataset_id, rows):
        """rows: (item_id, label, confidence|None, rationale, [evidence_id])"""
        b = self.rows('SELECT task, annotator_id FROM ref_batch WHERE batch_id=?', batch_id)[0]; n = 0
        for iid, label, conf, why, ev in rows:
            if not self.rows('SELECT 1 FROM ref_item WHERE dataset_id=? AND item_id=?', dataset_id, str(iid)): raise KeyError(f'item sconosciuto: {iid}')
            self.q('INSERT INTO ref_annotation(dataset_id,item_id,task,annotator_id,batch_id,label,confidence,rationale,evidence_ids,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                   dataset_id, str(iid), b['task'], b['annotator_id'], batch_id, label, conf, why, json.dumps(ev or []), now()); n += 1
        self.db.commit(); return n

    def add_evidence(self, dataset_id, item_id, kind, locator, excerpt, source_text=None, fuzzy=False):
        """verified: 1 = estratto presente nel testo sorgente (normalizzato); 2 = solo approssimato (rapidfuzz partial_ratio>=85, NON vale per il gold);
        0 = assente; NULL = non controllato."""
        ver = None
        if source_text is not None:
            q, s = norm(excerpt), norm(source_text); ver = int(bool(q) and q in s)
            if not ver and q and fuzzy:
                try:
                    from rapidfuzz import fuzz
                    ver = 2 if fuzz.partial_ratio(q, s) >= 85 else 0
                except ImportError: pass
        c = self.q('INSERT INTO ref_evidence(dataset_id,item_id,kind,locator,excerpt,verified,created_at) VALUES (?,?,?,?,?,?,?)', dataset_id, str(item_id), kind, locator, excerpt, ver, now())
        self.db.commit(); return c.lastrowid

    def define_task(self, task, evidence_policy, description=''):
        self.q('INSERT OR REPLACE INTO ref_task VALUES (?,?,?)', task, evidence_policy, description); self.db.commit()

    def confirm_evidence(self, evidence_id, confirmer_id, status, note):
        """status: 'parafrasi' (-> 3: il significato coincide, non il testo), 'non_testuale' (-> 4: fotogramma/misura verificati), 'respinta' (-> 0). Solo un umano registrato conferma."""
        k = self.rows('SELECT kind FROM ref_annotator WHERE annotator_id=?', confirmer_id)
        if not k or k[0]['kind'] != 'human' or not note.strip(): raise ValueError('conferma: umano registrato e nota obbligatori')
        self.q('UPDATE ref_evidence SET verified=? WHERE evidence_id=?', {'parafrasi': 3, 'non_testuale': 4, 'respinta': 0}[status], evidence_id); self.db.commit()

    def adjudicate(self, dataset_id, item_id, task, final_label, adjudicator_id, rationale):
        k = self.rows('SELECT kind FROM ref_annotator WHERE annotator_id=?', adjudicator_id)
        if not k or k[0]['kind'] != 'human': raise ValueError('l\'aggiudicazione richiede un annotatore umano registrato')
        if not rationale.strip(): raise ValueError('motivazione obbligatoria')
        self.q('INSERT INTO ref_adjudication(dataset_id,item_id,task,final_label,adjudicator_id,rationale,created_at) VALUES (?,?,?,?,?,?,?)', dataset_id, str(item_id), task, final_label, adjudicator_id, rationale, now())
        self.q("UPDATE ref_disagreement SET status='resolved' WHERE dataset_id=? AND item_id=? AND task=?", dataset_id, str(item_id), task); self.db.commit()

    def set_disagreement_reason(self, dataset_id, item_id, task, reason):
        self.q('UPDATE ref_disagreement SET reason=? WHERE dataset_id=? AND item_id=? AND task=?', reason, dataset_id, str(item_id), task); self.db.commit()

    # ---- tier ------------------------------------------------------------------------------------------------------
    def _anns(self, dataset_id, task):
        out = collections.defaultdict(list)
        for r in self.rows('SELECT a.item_id,a.label,a.confidence,a.annotator_id,a.created_at,n.kind,n.independence_group grp,b.saw_predictions saw,b.annotated_at FROM ref_annotation a '
                           'JOIN ref_annotator n USING(annotator_id) JOIN ref_batch b USING(batch_id) WHERE a.dataset_id=? AND a.task=?', dataset_id, task):
            out[r['item_id']].append(r)
        return out

    @staticmethod
    def tier_of(anns, adj, evidence_ok):
        if adj: return adj['final_label'], ('gold' if evidence_ok else 'silver'), 'aggiudicato da umano' + (' con evidenza verificata' if evidence_ok else ' senza evidenza verificata (resta silver)')
        valid = [a for a in anns if not a['saw']]
        if not valid: return None, 'unvalidated', 'nessuna annotazione valida (viste predizioni o assenti)'
        labs = collections.Counter(a['label'] for a in valid)
        if len(labs) > 1: return None, 'contested', 'disaccordo: ' + json.dumps(dict(labs), ensure_ascii=False)
        lab = next(iter(labs)); h = {a['annotator_id'] for a in valid if a['kind'] == 'human'}; g = {a['grp'] for a in valid if a['kind'] == 'ai'}
        if len(h) >= 2: return lab, 'silver', '>=2 umani concordi'
        if len(h) == 1 and g: return lab, 'silver', '1 umano + 1 AI concordi'
        if len(g) >= 2: return lab, 'silver', '>=2 AI di famiglie indipendenti concordi'
        if len(g) == 1 and len({a['annotator_id'] for a in valid if a['kind'] == 'ai'}) >= 2: return lab, 'unvalidated', 'AI della stessa famiglia: accordo non indipendente'
        return lab, 'unvalidated', 'un solo annotatore (' + valid[0]['kind'] + ')'

    # ---- audit -----------------------------------------------------------------------------------------------------
    def audit(self, dataset_id, task):
        from sklearn.metrics import cohen_kappa_score
        A = self._anns(dataset_id, task); n_items = self.rows('SELECT COUNT(*) c FROM ref_item WHERE dataset_id=?', dataset_id)[0]['c']
        by_ann = collections.defaultdict(dict)
        for iid, lst in A.items():
            for a in lst: by_ann[a['annotator_id']][iid] = a['label']
        rep = {'items': n_items, 'items_annotati': len(A), 'items_con_2+_annotatori': sum(len({a['annotator_id'] for a in l}) >= 2 for l in A.values()),
               'annotatori': {k: {'n': len(v), 'distribuzione': dict(collections.Counter(v.values()).most_common())} for k, v in by_ann.items()}, 'coppie': [], 'alpha_krippendorff': None}
        ids = sorted(by_ann)
        for i, x in enumerate(ids):
            for y in ids[i + 1:]:
                common = sorted(set(by_ann[x]) & set(by_ann[y]))
                if common:
                    a, b = [by_ann[x][c] for c in common], [by_ann[y][c] for c in common]
                    k = float(cohen_kappa_score(a, b)) if len(set(a + b)) > 1 else None
                    rep['coppie'].append({'a': x, 'b': y, 'n_comuni': len(common), 'accordo': round(sum(p == q for p, q in zip(a, b)) / len(common), 3), 'kappa': None if k is None or k != k else round(k, 3)})
        multi = [i for i, l in A.items() if len({a['annotator_id'] for a in l}) >= 2]
        if multi and len(ids) >= 2:
            try:
                import krippendorff
                lab = sorted({a['label'] for l in A.values() for a in l}); idx = {s: i for i, s in enumerate(lab)}
                M = np.array([[idx.get(by_ann[x].get(i), np.nan) for i in multi] for x in ids], dtype=float)
                if len(lab) > 1: rep['alpha_krippendorff'] = round(float(krippendorff.alpha(reliability_data=M, level_of_measurement='nominal')), 3)
            except ImportError: rep['alpha_krippendorff'] = 'libreria non installata'
        opened = 0
        for iid, l in A.items():
            vl = [a for a in l if not a['saw']]; labs = collections.Counter(a['label'] for a in vl)
            if len(labs) > 1:
                self.q("INSERT OR IGNORE INTO ref_disagreement VALUES (?,?,?,?,?,?,?)", dataset_id, iid, task, json.dumps(dict(labs), ensure_ascii=False), None, 'open', now()); opened += 1
        self.db.commit()
        rep['disaccordi_aperti'] = self.rows("SELECT COUNT(*) c FROM ref_disagreement WHERE dataset_id=? AND task=? AND status='open'", dataset_id, task)[0]['c']
        rep['disaccordi_senza_motivazione'] = self.rows("SELECT COUNT(*) c FROM ref_disagreement WHERE dataset_id=? AND task=? AND reason IS NULL", dataset_id, task)[0]['c']
        rep['bassa_confidenza_<0.6'] = sum(any(a['confidence'] is not None and a['confidence'] < .6 for a in l) for l in A.values())
        rep['batch_con_predizioni_viste'] = self.rows('SELECT COUNT(*) c FROM ref_batch WHERE task=? AND saw_predictions=1', task)[0]['c']
        rep['batch_senza_data_annotazione'] = self.rows('SELECT COUNT(*) c FROM ref_batch WHERE task=? AND annotated_at IS NULL', task)[0]['c']
        # distorsione: prevalenza di ciascun annotatore contro la media degli altri sugli stessi item (solo se >=20 comuni)
        bias = []
        for x in ids:
            for y in ids:
                common = sorted(set(by_ann[x]) & set(by_ann[y]))
                if x < y and len(common) >= 20:
                    for L in sorted({by_ann[x][c] for c in common} | {by_ann[y][c] for c in common}):
                        dx = sum(by_ann[x][c] == L for c in common) / len(common); dy = sum(by_ann[y][c] == L for c in common) / len(common)
                        if abs(dx - dy) > .15: bias.append({'etichetta': L, x: round(dx, 3), y: round(dy, 3), 'n': len(common)})
        rep['distorsioni_prevalenza'] = bias
        # incoerenza: stesso testo normalizzato, etichette finali diverse
        texts = collections.defaultdict(set)
        for r in self.rows('SELECT item_id,payload_json FROM ref_item WHERE dataset_id=?', dataset_id):
            t = norm(json.loads(r['payload_json']).get('text', ''))
            if t and r['item_id'] in A: texts[t].add(r['item_id'])
        bad = 0
        for t, s in texts.items():
            if len(s) > 1 and len({tuple(sorted({a['label'] for a in A[i] if not a['saw']})) for i in s}) > 1: bad += 1
        rep['testi_duplicati_con_etichette_diverse'] = bad
        ev = self.rows('SELECT COUNT(*) n, SUM(verified=1) ok, SUM(verified=2) ap, SUM(verified=3) pf, SUM(verified=4) nt, SUM(verified=0) ko, SUM(verified IS NULL) nc FROM ref_evidence WHERE dataset_id=?', dataset_id)[0]
        rep['evidenze'] = {'totale': ev['n'], 'verificate_identiche': ev['ok'] or 0, 'solo_approssimate_non_confermate': ev['ap'] or 0, 'parafrasi_confermate': ev['pf'] or 0, 'non_testuali_confermate': ev['nt'] or 0, 'assenti': ev['ko'] or 0, 'non_controllate': ev['nc'] or 0}
        return rep

    # ---- snapshot versionati ------------------------------------------------------------------------------------------
    def snapshot(self, dataset_id, task, notes=''):
        split = {r['item_id']: r['split'] for r in self.rows('SELECT item_id,split FROM ref_item WHERE dataset_id=?', dataset_id)}
        A = self._anns(dataset_id, task); adj = {r['item_id']: r for r in self.rows('SELECT * FROM ref_adjudication WHERE dataset_id=? AND task=? ORDER BY adj_id', dataset_id, task)}
        pol = (self.rows('SELECT evidence_policy p FROM ref_task WHERE task=?', task) or [{'p': 'text_support'}])[0]['p']
        okv = {'metadata': None, 'text_support': (1, 3), 'visual': (4,), 'measurement': (4,)}[pol]
        evok = set(split) if okv is None else {r['item_id'] for r in self.rows('SELECT item_id,verified FROM ref_evidence WHERE dataset_id=?', dataset_id) if r['verified'] in okv}
        out = sorted((i, *self.tier_of(A.get(i, []), adj.get(i), i in evok), split[i]) for i in set(A) | set(adj))
        ver = (self.rows('SELECT MAX(version) v FROM ref_snapshot WHERE dataset_id=? AND task=?', dataset_id, task)[0]['v'] or 0) + 1
        tiers = dict(collections.Counter(t for _, _, t, _, _ in out))
        sid = self.q('INSERT INTO ref_snapshot(dataset_id,task,version,manifest_sha256,n_items,tiers_json,notes,created_at) VALUES (?,?,?,?,?,?,?,?)', dataset_id, task, ver,
                     sha(json.dumps([[i, l, t] for i, l, t, _, _ in out], ensure_ascii=False)), len(out), json.dumps(tiers), notes, now()).lastrowid
        for i, l, t, why, sp in out: self.q('INSERT INTO ref_snapshot_item VALUES (?,?,?,?,?,?)', sid, i, l, t, sp, why)
        self.db.commit(); return sid

    def labels(self, snapshot_id, split='dev', tier_min='silver', who='', purpose=''):
        ds = self.rows('SELECT dataset_id FROM ref_snapshot WHERE snapshot_id=?', snapshot_id)[0]['dataset_id']
        if split == 'test' and not purpose.strip(): raise PermissionError('lettura del test: serve una motivazione (purpose)')
        r = {x['item_id']: x['label'] for x in self.rows('SELECT item_id,label,tier FROM ref_snapshot_item WHERE snapshot_id=? AND split=?', snapshot_id, split)
             if TIER_RANK[x['tier']] >= TIER_RANK[tier_min] and x['label'] is not None}
        self.q('INSERT INTO ref_access_log(who,action,dataset_id,split,n_items,purpose,created_at) VALUES (?,?,?,?,?,?,?)', who, 'read_labels', ds, split, len(r), purpose, now()); self.db.commit(); return r

    # ---- algoritmi, valutazione, confronto, storia ------------------------------------------------------------------------
    def register_run(self, algorithm_id, algo_version, code_sha256, params, dataset_id, task, predictions, who='', note='', domain=None):
        """predictions: item_id -> label | (label, score) | score(float). Registra PRIMA di leggere le etichette di test."""
        rid = self.q('INSERT INTO ref_run(algorithm_id,algo_version,code_sha256,params_json,dataset_id,task,who,note,created_at) VALUES (?,?,?,?,?,?,?,?,?)', algorithm_id, algo_version, code_sha256,
                     json.dumps(params, sort_keys=True), dataset_id, task, who, note, now()).lastrowid
        for i, p in predictions.items():
            lab, sc = (p if isinstance(p, tuple) else (None, p) if isinstance(p, (int, float)) else (p, None))
            self.q('INSERT INTO ref_prediction VALUES (?,?,?,?)', rid, str(i), lab, sc)
        for i in (domain if domain is not None else predictions): self.q('INSERT OR IGNORE INTO ref_run_domain VALUES (?,?)', rid, str(i))
        self.db.commit(); return rid

    def _core(self, run_id, snapshot_id, split, tier_min, positive, who):
        from sklearn.metrics import f1_score, average_precision_score, roc_auc_score
        run = self.rows('SELECT * FROM ref_run WHERE run_id=?', run_id)[0]
        truth = self.labels(snapshot_id, split, tier_min, who or run['who'], f'valutazione run {run_id}' if split == 'test' else ''); P = {r['item_id']: r for r in self.rows('SELECT * FROM ref_prediction WHERE run_id=?', run_id)}
        dom = {r['item_id'] for r in self.rows('SELECT item_id FROM ref_run_domain WHERE run_id=?', run_id)} or set(P)
        ids = sorted(i for i in truth if i in dom); have = [i for i in ids if i in P]
        m = {'n_riferimento_nel_dominio': len(ids), 'n_riferimento_totale': len(truth), 'n_con_predizione': len(have), 'copertura_nel_dominio': round(len(have) / len(ids), 3) if ids else None}
        correct = {}
        if have and all(P[i]['label'] is not None or P[i]['score'] is None for i in have) and any(P[i]['label'] is not None for i in have):
            ans = [i for i in have if P[i]['label'] not in (None, 'astensione')]; m['astensioni'] = len(have) - len(ans)
            correct = {i: int(P[i]['label'] == truth[i]) for i in have if P[i]['label'] not in (None, 'astensione')}
            if ans:
                y, p = [truth[i] for i in ans], [P[i]['label'] for i in ans]
                m.update(accuratezza_sulle_risposte=round(float(np.mean([a == b for a, b in zip(y, p)])), 3), macro_f1=round(float(f1_score(y, p, average='macro', zero_division=0)), 3),
                         accuratezza_con_astensioni_sbagliate=round(sum(correct.values()) / len(have), 3))
        elif have and positive is not None:
            y = np.array([truth[i] in positive for i in have]); s = np.array([P[i]['score'] if P[i]['score'] is not None else -1e9 for i in have])
            if 0 < y.sum() < len(y): m.update(average_precision=round(float(average_precision_score(y, s)), 3), auc=round(float(roc_auc_score(y, s)), 3), positivi=int(y.sum()))
            correct = {i: int(v) for i, v in zip(have, y)}  # solo per ordinamenti: non usato nei confronti pairwise
        rng = np.random.default_rng(0); c = np.array(list(correct.values()))
        if len(c) > 1 and 'macro_f1' in m: b = [c[rng.integers(0, len(c), len(c))].mean() for _ in range(1000)]; m['accuratezza_IC95'] = [round(float(np.percentile(b, 2.5)), 3), round(float(np.percentile(b, 97.5)), 3)]
        ann_t = [r['annotated_at'] for r in self.rows('SELECT DISTINCT b.annotated_at FROM ref_snapshot_item s JOIN ref_snapshot sn USING(snapshot_id) JOIN ref_annotation a ON a.dataset_id=sn.dataset_id AND a.item_id=s.item_id AND a.task=sn.task '
                                                     'JOIN ref_batch b USING(batch_id) WHERE s.snapshot_id=?', snapshot_id)]
        flags = {'prospettica': None if (not ann_t or any(t is None for t in ann_t)) else bool(run['created_at'] <= min(ann_t)), 'campione_piccolo_n<30': len(have) < 30,
                 'test_letto_prima_del_run': bool(self.rows("SELECT 1 FROM ref_access_log WHERE who=? AND split='test' AND created_at<=? AND dataset_id=? AND purpose NOT LIKE 'valutazione run%' LIMIT 1", run['who'], run['created_at'], run['dataset_id'])) if run['who'] else None}
        return m, flags, correct

    def evaluate(self, run_id, snapshot_id, split='test', tier_min='silver', positive=None, who=''):
        m, f, _ = self._core(run_id, snapshot_id, split, tier_min, positive, who)
        self.q('INSERT INTO ref_evaluation(run_id,snapshot_id,split,tier_min,metrics_json,flags_json,created_at) VALUES (?,?,?,?,?,?,?)', run_id, snapshot_id, split, tier_min, json.dumps(m), json.dumps(f), now()); self.db.commit()
        return {'metriche': m, 'avvisi': f}

    def compare(self, run_ids, snapshot_id, split='test', tier_min='silver', positive=None):
        res, base = [], None
        for r in run_ids:
            m, f, c = self._core(r, snapshot_id, split, tier_min, positive, ''); row = {'run': r, **{k: v for k, v in m.items()}, 'avvisi': f}
            if base is None: base = c
            elif c and base and 'macro_f1' in m:
                common = sorted(set(base) & set(c)); d = np.array([c[i] - base[i] for i in common]); rng = np.random.default_rng(0)
                if len(d) > 1: bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(2000)]; row['diff_accuratezza_vs_primo'] = {'n': len(d), 'media': round(float(d.mean()), 3), 'IC95': [round(float(np.percentile(bs, 2.5)), 3), round(float(np.percentile(bs, 97.5)), 3)]}
            res.append(row)
        return res

    def history(self, algorithm_id, task):
        return self.rows('SELECT r.algo_version, r.code_sha256, s.version snapshot, e.split, e.tier_min, e.metrics_json, e.flags_json, e.created_at FROM ref_evaluation e JOIN ref_run r USING(run_id) '
                         'JOIN ref_snapshot s ON s.snapshot_id=e.snapshot_id WHERE r.algorithm_id=? AND r.task=? ORDER BY e.created_at, e.eval_id', algorithm_id, task)
