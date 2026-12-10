"""Import the existing light-therapy census into the existing local evidence store.

Input files are read-only; snapshots, source rows, candidate assessments and observations
are separate from historical reviews and from model-generated claims. No network calls.
"""
from __future__ import annotations
import hashlib, json, sqlite3
from datetime import datetime, timezone
from pathlib import Path
from amazon_search.learning.store import LearningStore
from amazon_search.learning.ingest import file_sha256

DATASET = 'light_therapy_amazon_it_20261210'

def sha(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()

def import_census(db: Path, folder: Path) -> dict:
    db=Path(db); folder=Path(folder)
    if not db.is_file(): raise FileNotFoundError(db)
    source=folder/'prodotti.json'; waves=folder/'query_saturazione.json'; raw=folder/'amazon_ricerche.jsonl'
    rows=json.loads(source.read_text(encoding='utf-8-sig'))
    if not isinstance(rows,list): raise ValueError('prodotti.json deve essere lista')
    for r in rows:
        if not isinstance(r,dict) or not r.get('asin') or not r.get('title'): raise ValueError('record ASIN o titolo assente')
    digest=file_sha256(raw)
    # Reject dataset-id collisions, rather than silently associating a changed source.
    with sqlite3.connect(db) as con:
        old=con.execute('SELECT source_sha256 FROM datasets WHERE dataset_id=?',(DATASET,)).fetchone()
        if old and old[0] != digest: raise ValueError('Dataset esistente con hash diverso: usare una versione nuova')
    store=LearningStore(db)
    store.register_dataset(DATASET,source_name='OpenWeb Ninja Amazon.it',source_version='2026-12-10',
       evidence_period='current',category='light therapy',sampling_design='12 queries in 5 languages, first page only; non-representative, non exhaustive',
       snapshot_date='2026-12-10',source_uri=str(raw),source_sha256=digest,license_note='Provider listing data; terms and redistribution require verification')
    prepared=[]
    for r in rows:
        product={'asin':r['asin'],'title':r['title'],'category':'light therapy',
                 'description':'','specs':{'source_url':r.get('url'),'photo_url':r.get('image')}}
        prepared.append((product,'asin:'+r['asin']))
    store.add_products_batch(DATASET,prepared)
    with store.connect() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS research_sources (source_id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id), uri TEXT NOT NULL, sha256 TEXT NOT NULL, role TEXT NOT NULL, acquired_at TEXT NOT NULL, terms_note TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_listing_observations (observation_id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id), source_id TEXT NOT NULL REFERENCES research_sources(source_id), asin TEXT NOT NULL, observation_json TEXT NOT NULL, observed_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_assessments (assessment_id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id), asin TEXT NOT NULL, status TEXT NOT NULL, rationale TEXT NOT NULL, assessed_by TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_query_runs (query_id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id), source_id TEXT NOT NULL REFERENCES research_sources(source_id), query_text TEXT NOT NULL, language TEXT NOT NULL, result_count INTEGER, raw_json TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS research_observations_asin ON research_listing_observations(asin);
        ''')
        now=datetime.now(timezone.utc).isoformat(); source_id=sha(DATASET+'\0'+digest)
        con.execute('INSERT OR IGNORE INTO research_sources VALUES (?,?,?,?,?,?,?)',(source_id,DATASET,str(raw),digest,'raw_search_snapshot',now,'Provider data; no rights determination'))
        obs_n=0
        with raw.open(encoding='utf-8-sig') as f:
            for i,line in enumerate(f):
                if not line.strip():continue
                q=json.loads(line); query=q.get('query',''); entries=q.get('data',{}).get('data',{}).get('products',[])
                qid=sha(DATASET+'\0'+digest+'\0query\0'+str(i))
                con.execute('INSERT OR IGNORE INTO research_query_runs VALUES (?,?,?,?,?,?,?)',(qid,DATASET,source_id,query,q.get('language','unknown'),len(entries),json.dumps({'http':q.get('http'),'captured_utc':q.get('captured_utc')},ensure_ascii=False)))
                for j,item in enumerate(entries):
                    if not item.get('asin'):continue
                    oid=sha(qid+'\0'+str(j));con.execute('INSERT OR IGNORE INTO research_listing_observations VALUES (?,?,?,?,?,?)',(oid,DATASET,source_id,item['asin'],json.dumps(item,ensure_ascii=False),q.get('captured_utc') or now));obs_n+=1
        for row in rows:
            status=row.get('status') or 'da_verificare';reason=row.get('reason') or 'Non verificato'
            aid=sha(DATASET+'\0'+row['asin']+'\0'+status+'\0'+reason)
            con.execute('INSERT OR IGNORE INTO research_assessments VALUES (?,?,?,?,?,?,?)',(aid,DATASET,row['asin'],status,reason,'preexisting_heuristic_unreviewed',now))
        return {'dataset_id':DATASET,'input_unique_products':len(rows),'observations_seen':obs_n,
                'stored_products':con.execute('SELECT count(*) FROM products WHERE dataset_id=?',(DATASET,)).fetchone()[0],
                'stored_observations':con.execute('SELECT count(*) FROM research_listing_observations WHERE dataset_id=?',(DATASET,)).fetchone()[0],
                'stored_queries':con.execute('SELECT count(*) FROM research_query_runs WHERE dataset_id=?',(DATASET,)).fetchone()[0],
                'stored_assessments':con.execute('SELECT count(*) FROM research_assessments WHERE dataset_id=?',(DATASET,)).fetchone()[0],
                'source_sha256':digest}

if __name__ == '__main__':
 import argparse
 ap=argparse.ArgumentParser();ap.add_argument('--db',type=Path,required=True);ap.add_argument('--input',type=Path,required=True)
 args=ap.parse_args();print(json.dumps(import_census(args.db,args.input),indent=2))
