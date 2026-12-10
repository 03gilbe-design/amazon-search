import csv, tempfile, os
from amazon_search.learning.rules import RuleExtractor
from amazon_search.learning.video_link import record_video_evidence
from amazon_search.video.relevance import score_request


def test_rules_extractor_cites_verbatim():
    t = 'Allora la camera posteriore di notte registra bene. Il prezzo e 79 euro. Il cane dorme.'
    r = RuleExtractor('camera posteriore').extract(t)
    assert len(r['claims']) == 2 and r['relations'] == []
    assert all(c['evidence_quote'] in t for c in r['claims'])          # citazione identica
    assert r['claims'][0]['polarity'] == 'positive' and r['claims'][1]['value'] == '79'


def test_video_link_end_to_end_no_model():
    meta = {'a': {'title': 'Dashcam X', 'segments': [{'t': 12, 'text': 'La camera posteriore ha problemi di notte e perde nitidezza. ' * 2}]},
            'b': {'title': 'Ricetta', 'segments': [{'t': 0, 'text': 'Mescolare i pomodori con calma per cinque minuti.'}]}}
    rows = score_request(meta, 'camera posteriore')
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, 'e.csv'); r = record_video_evidence(os.path.join(d, 'x.db'), 'camera posteriore', meta, rows, out_csv=out, model='non/esiste')
        assert r['estrattore'] == 'regole-v1' and 'non disponibile' in r['note'] and r['claims'] >= 1, r
        c = list(csv.DictReader(open(out, encoding='utf-8')))
        assert c and c[0]['video_id'] == 'a' and c[0]['secondo'] == '12' and c[0]['link'].endswith('?t=12s') and c[0]['polarita'] == 'negative', c
        r2 = record_video_evidence(os.path.join(d, 'x.db'), 'camera posteriore', meta, rows)   # idempotente: niente doppioni
        assert r2['claims'] == 0
