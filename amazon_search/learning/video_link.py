"""Collega l'archivio di prove (`learning`) al flusso video: dopo il raggruppamento/rilevanza, le finestre di trascrizione dei video
pertinenti entrano come prove append-only e se ne estraggono atomi con CITAZIONE identica. Estrattore predefinito: regole (gratis, senza modello);
con `model=` un modello locale gia' scaricato (nessun download, nessuna API)."""
import csv
import hashlib
import re
from pathlib import Path

from amazon_search.video.relevance import windows
from .batch import extract_pending_reviews
from .rules import RuleExtractor
from .store import LearningStore


def _slug(s):
    return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')[:40] or 'richiesta'


def record_video_evidence(db, request, meta, relevance_rows, out_csv=None, model=None, synonyms=(), min_verdict=('pertinente', 'incerto')):
    """-> {'dataset_id','estrattore','finestre','claims','note'}. Mai bloccante: se il modello locale manca usa le regole e lo scrive in 'note'."""
    keep = [r['id'] for r in relevance_rows if r.get('verdict') in min_verdict]
    dsid = f'video_{_slug(request)}'; store = LearningStore(db); note = ''
    sig = hashlib.sha256('|'.join(sorted(keep)).encode()).hexdigest()
    store.register_dataset(dsid, source_name='video_pipeline', source_version='1', evidence_period='current', category=_slug(request),
                           sampling_design='video selezionati per rilevanza testuale; non rappresentativo', source_uri='video_pipeline', source_sha256=sig)
    rows, n = [], 0
    for vid in keep:
        for t, text in windows(meta[vid])[1:]:   # solo la trascrizione; titolo/descrizione sono gia' nei metadati
            rows.append(({'asin': vid.upper(), 'title': meta[vid].get('title', ''), 'text': text}, f'{vid}@{int(t or 0)}', 1.0)); n += 1
    if rows: store.add_reviews_batch(dsid, rows)
    extractor, mid = RuleExtractor(request, synonyms), 'regole-v1'
    if model:
        try:
            from .semantics import LocalTransformersExtractor
            extractor, mid = LocalTransformersExtractor(model, local_files_only=True), model
        except Exception as exc:
            note = f'modello locale {model!r} non disponibile ({type(exc).__name__}): uso le regole'
    res = extract_pending_reviews(store, dsid, extractor, model_id=mid, extractor_version='video-v1') if n else {'claims': 0}
    if out_csv:
        with store.connect() as con:
            cl = con.execute('SELECT r.source_row_id src, c.criterion, c.polarity, c.value_json, c.unit, c.evidence_quote FROM claims c JOIN reviews r ON r.record_id=c.review_id '
                             'WHERE c.dataset_id=? AND c.model_id=? ORDER BY r.source_row_id', (dsid, mid)).fetchall()
        with open(out_csv, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f); w.writerow(['video_id', 'secondo', 'link', 'atomo', 'polarita', 'valore', 'unita', 'citazione'])
            for r in cl:
                vid, _, t = r['src'].partition('@'); w.writerow([vid, t, f'https://youtu.be/{vid}?t={t}s', r['criterion'], r['polarity'], r['value_json'], r['unit'], r['evidence_quote']])
    return {'dataset_id': dsid, 'estrattore': mid, 'finestre': n, 'claims': res.get('claims', 0), 'note': note}
