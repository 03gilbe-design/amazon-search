import sys, os, sqlite3, unittest, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from amazon_search.refbench import RefBench

def make(n=40):
    rb = RefBench(':memory:'); rb.add_dataset('d', 'demo', 'qualsiasi')
    rb.add_items('d', [(f'i{k}', f'g{k // 2}', {'text': f'titolo {k}'}) for k in range(n)])
    for a, kind, grp in [('h1', 'human', None), ('h2', 'human', None), ('aiA', 'ai', 'famA'), ('aiA2', 'ai', 'famA'), ('aiB', 'ai', 'famB'), ('x', 'unspecified', None)]: rb.add_annotator(a, kind, grp)
    return rb

def ann(rb, who, rows, saw=False):
    b = rb.add_batch('t', who, 'prot', saw_predictions=saw, annotated_at='2026-01-01T00:00:00'); rb.add_annotations(b, 'd', [(i, l, None, '', []) for i, l in rows])

class T(unittest.TestCase):
    def tier(self, rb, i='i0'):
        s = rb.snapshot('d', 't'); r = rb.rows('SELECT tier,label FROM ref_snapshot_item WHERE snapshot_id=? AND item_id=?', s, i)[0]; return r['tier'], r['label']

    def test_raw_immutable_and_annotations_append_only(self):
        rb = make(); ann(rb, 'h1', [('i0', 'a')])
        for sql in ("UPDATE ref_item SET split='dev'", 'DELETE FROM ref_item', "UPDATE ref_annotation SET label='z'", 'DELETE FROM ref_annotation'):
            with self.assertRaises(sqlite3.IntegrityError): rb.q(sql)

    def test_ai_agreement_never_gold(self):
        rb = make(); ann(rb, 'aiA', [('i0', 'a')]); ann(rb, 'aiA2', [('i0', 'a')]); self.assertEqual(self.tier(rb), ('unvalidated', 'a'))  # stessa famiglia
        ann(rb, 'aiB', [('i0', 'a')]); self.assertEqual(self.tier(rb), ('silver', 'a'))  # famiglie indipendenti: silver, mai gold
        rb.add_evidence('d', 'i0', 'testo', 'x', 'abc', 'abc def'); self.assertEqual(self.tier(rb)[0], 'silver')  # nemmeno con evidenza verificata
        with self.assertRaises(ValueError): rb.adjudicate('d', 'i0', 't', 'a', 'aiB', 'perche')  # un AI non aggiudica

    def test_gold_needs_human_adjudication_and_verified_evidence(self):
        rb = make(); ann(rb, 'aiA', [('i0', 'a')]); ann(rb, 'h1', [('i0', 'b')]); self.assertEqual(self.tier(rb), ('contested', None))
        rb.adjudicate('d', 'i0', 't', 'b', 'h2', 'il titolo dice b'); self.assertEqual(self.tier(rb), ('silver', 'b'))  # senza evidenza verificata
        rb.add_evidence('d', 'i0', 'testo', 'x', 'non presente', 'tutt altro'); self.assertEqual(self.tier(rb)[0], 'silver')  # evidenza non verificata
        rb.add_evidence('d', 'i0', 'testo', 'x', 'il Titolo   dice', 'bla il titolo dice b bla'); self.assertEqual(self.tier(rb), ('gold', 'b'))
        with self.assertRaises(ValueError): rb.adjudicate('d', 'i1', 't', 'a', 'h1', '  ')  # motivazione obbligatoria

    def test_fuzzy_evidence_does_not_count_for_gold(self):
        rb = make(); ann(rb, 'h1', [('i0', 'a')]); rb.add_evidence('d', 'i0', 'testo', 'x', 'the quick brown fox jumped', 'xx the quick brown fox jumps xx', fuzzy=True)
        self.assertEqual(rb.rows('SELECT verified FROM ref_evidence')[0]['verified'], 2); rb.adjudicate('d', 'i0', 't', 'a', 'h2', 'ok'); self.assertEqual(self.tier(rb), ('silver', 'a'))

    def test_evidence_policy_by_task_and_coverage_in_domain(self):
        rb = make(); ann(rb, 'h1', [('i0', 'a'), ('i1', 'a')]); rb.define_task('t', 'metadata'); rb.adjudicate('d', 'i0', 't', 'a', 'h2', 'dal titolo')
        self.assertEqual(self.tier(rb), ('gold', 'a'))  # compito tematico: nessuna citazione richiesta
        rb2 = make(); ann(rb2, 'h1', [('i0', 'a')]); rb2.define_task('t', 'measurement'); rb2.adjudicate('d', 'i0', 't', 'a', 'h2', 'x'); e = rb2.add_evidence('d', 'i0', 'misura', '12 lux', '12 lux', '12 lux')
        self.assertEqual(self.tier(rb2)[0], 'silver'); rb2.confirm_evidence(e, 'h2', 'non_testuale', 'letto sul luxmetro'); self.assertEqual(self.tier(rb2)[0], 'gold')
        with self.assertRaises(ValueError): rb2.confirm_evidence(e, 'aiB', 'parafrasi', 'x')  # un AI non conferma
        rb3 = make(60); ann(rb3, 'h1', [(f'i{k}', 'a') for k in range(60)]); s = rb3.snapshot('d', 't'); tr = rb3.labels(s, 'dev', 'unvalidated', 'x')
        half = sorted(tr)[:10]; run = rb3.register_run('al', '1', 'h', {}, 'd', 't', {i: 'a' for i in half}, domain=half); r = rb3.evaluate(run, s, 'dev', 'unvalidated')['metriche']
        self.assertEqual(r['n_riferimento_nel_dominio'], 10); self.assertEqual(r['copertura_nel_dominio'], 1.0); self.assertGreater(r['n_riferimento_totale'], 10)

    def test_unspecified_and_single_ai_are_unvalidated(self):
        rb = make(); ann(rb, 'x', [('i0', 'a')]); ann(rb, 'aiA', [('i1', 'a')]); self.assertEqual(self.tier(rb, 'i0')[0], 'unvalidated'); self.assertEqual(self.tier(rb, 'i1')[0], 'unvalidated')

    def test_annotations_made_seeing_predictions_are_ignored(self):
        rb = make(); ann(rb, 'h1', [('i0', 'a')], saw=True); ann(rb, 'h2', [('i0', 'a')], saw=True); self.assertEqual(self.tier(rb), ('unvalidated', None))

    def test_split_is_group_aware_and_test_reads_are_logged(self):
        rb = make(60); sp = {r['item_id']: r['split'] for r in rb.rows('SELECT item_id,split FROM ref_item')}
        for k in range(0, 60, 2): self.assertEqual(sp[f'i{k}'], sp[f'i{k + 1}'])
        ann(rb, 'h1', [(f'i{k}', 'a') for k in range(60)]); s = rb.snapshot('d', 't')
        with self.assertRaises(PermissionError): rb.labels(s, 'test', 'unvalidated', 'dev1')
        rb.labels(s, 'test', 'unvalidated', 'dev1', 'valutazione finale'); self.assertEqual(rb.rows('SELECT COUNT(*) c FROM ref_access_log')[0]['c'], 1)

    def test_snapshots_versioned_and_deterministic(self):
        rb = make(); ann(rb, 'h1', [('i0', 'a'), ('i1', 'b')]); a = rb.snapshot('d', 't'); b = rb.snapshot('d', 't')
        r = rb.rows('SELECT version,manifest_sha256 FROM ref_snapshot ORDER BY snapshot_id'); self.assertEqual([x['version'] for x in r], [1, 2]); self.assertEqual(r[0]['manifest_sha256'], r[1]['manifest_sha256'])

    def test_evaluate_prospective_flag_and_abstention(self):
        rb = make(60); ann(rb, 'h1', [(f'i{k}', 'a' if k % 2 else 'b') for k in range(60)]); s = rb.snapshot('d', 't')
        test_ids = sorted(rb.labels(s, 'test', 'unvalidated', 'x', 'p')); truth = rb.labels(s, 'test', 'unvalidated', 'x', 'p')
        pred = {i: (truth[i] if n % 4 else 'astensione') for n, i in enumerate(test_ids)}
        run = rb.register_run('alg', '1', 'h', {}, 'd', 't', pred, who='dev1'); e = rb.evaluate(run, s, 'test', 'unvalidated', who='dev1')
        self.assertEqual(e['metriche']['accuratezza_sulle_risposte'], 1.0); self.assertGreater(e['metriche']['astensioni'], 0); self.assertFalse(e['avvisi']['prospettica'])  # run registrato dopo l'annotazione

    def test_audit_kappa_disagreement_and_duplicates(self):
        rb = make(); rb.add_items('d', [('dup', 'gz', {'text': 'Stesso   Titolo!'}), ('dup2', 'gy', {'text': 'stesso titolo'})])
        ann(rb, 'h1', [(f'i{k}', 'a' if k % 3 else 'b') for k in range(40)] + [('dup', 'a'), ('dup2', 'b')]); ann(rb, 'aiB', [(f'i{k}', 'a' if k % 4 else 'b') for k in range(40)])
        r = rb.audit('d', 't'); self.assertEqual(r['coppie'][0]['n_comuni'], 40); self.assertIsNotNone(r['coppie'][0]['kappa']); self.assertGreater(r['disaccordi_aperti'], 0)
        self.assertEqual(r['disaccordi_senza_motivazione'], r['disaccordi_aperti']); self.assertEqual(r['testi_duplicati_con_etichette_diverse'], 1)

if __name__ == '__main__': unittest.main(verbosity=1)
