import csv, json, os, tempfile
from amazon_search.video import validation_set, video_pipeline


def test_validation_set_selfcheck():
    validation_set.demo()


def test_query_variants_generic():
    q = video_pipeline.query_variants('cuffie xyz', 'microfono')
    assert q[0] == 'cuffie xyz' and 'cuffie xyz microfono' in q and len(q) == len(set(q))


def _meta():
    m = {}
    for b in ('Acme', 'Zeta', 'Omni'):
        for k, kind in enumerate(('review notte test', 'installare firmware', 'unboxing scatola', 'camera posteriore test')):
            for j in range(4): m[f'{b}{k}{j}'.ljust(11, 'x')] = {'snippet': {'title': f'{b} Q{k}7 {kind} {j}', 'description': ''}}   # formato API accettato
    m['Acme30x'.ljust(11, 'x')]['segments'] = [{'t': 42, 'text': 'qui la camera posteriore di notte ha problemi e perde dettaglio.'}]
    return m


def test_pipeline_end_to_end_free_mode():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        mp = os.path.join(d, 'm.json'); json.dump(_meta(), open(mp, 'w', encoding='utf-8')); out = os.path.join(d, 'o')
        r = video_pipeline.run('prodotto finto', out, meta_path=mp, request='camera posteriore', n_transcripts=0, embedder='hash',
                               evidence_db=os.path.join(d, 'e.db'), validation=8, say=lambda m: None)
        assert r and r['organize']['report']['chiamate_esterne'] == 0
        top = next(csv.DictReader(open(os.path.join(out, 'rilevanza.csv'), encoding='utf-8')))
        assert top['verdetto'] == 'pertinente'
        ev = list(csv.DictReader(open(os.path.join(out, 'evidenze.csv'), encoding='utf-8')))
        assert ev and ev[0]['link'].endswith('?t=42s')
        head = open(os.path.join(out, 'DA_GIUDICARE.csv'), encoding='utf-8-sig').readline()
        assert 'rank' not in head and 'score' not in head and 'group' not in head.replace('source_group', '')


def test_no_videos_says_what_to_do(monkeypatch):
    msgs = []
    monkeypatch.setattr(video_pipeline, 'collect', lambda *a, **k: {})
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        assert video_pipeline.run('x', d, say=msgs.append) is None
    assert any('YOUTUBE_API_KEY' in m and '--meta' in m for m in msgs)
