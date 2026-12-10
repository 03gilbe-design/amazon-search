"""Append-only SQLite provenance store for historical and current evidence."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .identity import classify_product_role, compare_product_identity, hash_reviewer, stable_hash
from .semantics import validate_extraction

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS datasets (
 dataset_id TEXT PRIMARY KEY, source_name TEXT NOT NULL, source_version TEXT NOT NULL,
 evidence_period TEXT NOT NULL CHECK(evidence_period IN ('historical','current')),
 category TEXT NOT NULL, snapshot_date TEXT, source_uri TEXT, source_sha256 TEXT,
 sampling_design TEXT NOT NULL, license_note TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
 record_id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
 source_row_id TEXT NOT NULL, asin TEXT, parent_asin TEXT, model TEXT, title TEXT NOT NULL, description TEXT,
 role TEXT NOT NULL, role_confidence REAL, role_status TEXT NOT NULL,
 specs_json TEXT NOT NULL, category TEXT NOT NULL, raw_date TEXT,
 review_count INTEGER, average_rating REAL,
 UNIQUE(dataset_id, source_row_id)
);
CREATE INDEX IF NOT EXISTS products_asin ON products(asin);
CREATE INDEX IF NOT EXISTS products_parent ON products(parent_asin);
CREATE TABLE IF NOT EXISTS reviews (
 record_id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
 source_row_id TEXT NOT NULL, asin TEXT, parent_asin TEXT, reviewer_hash TEXT,
 review_date TEXT, raw_timestamp TEXT, rating REAL, verified_purchase INTEGER,
 title TEXT, text TEXT NOT NULL, text_hash TEXT NOT NULL,
 duplicate_status TEXT NOT NULL, duplicate_of TEXT, sample_weight REAL NOT NULL DEFAULT 1.0,
 UNIQUE(dataset_id, source_row_id)
);
CREATE INDEX IF NOT EXISTS reviews_asin ON reviews(asin);
CREATE INDEX IF NOT EXISTS reviews_text_hash ON reviews(asin, text_hash);
CREATE TABLE IF NOT EXISTS ontology_candidates (
 criterion_id TEXT PRIMARY KEY, category TEXT NOT NULL, label TEXT NOT NULL,
 normalized_label TEXT NOT NULL, ontology_version TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('candidate','accepted','rejected','merged')),
 canonical_id TEXT, first_seen_dataset TEXT NOT NULL REFERENCES datasets(dataset_id),
 first_seen_review TEXT NOT NULL REFERENCES reviews(record_id), first_seen_at TEXT NOT NULL,
 resolution_note TEXT
);
CREATE TABLE IF NOT EXISTS ontology_decisions (
 decision_id TEXT PRIMARY KEY, criterion_id TEXT NOT NULL REFERENCES ontology_candidates(criterion_id),
 from_status TEXT NOT NULL, to_status TEXT NOT NULL, canonical_id TEXT,
 rationale TEXT NOT NULL, decided_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS offers (
 offer_id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
 asin TEXT NOT NULL, observed_at TEXT NOT NULL, evidence_period TEXT NOT NULL
 CHECK(evidence_period IN ('historical','current')),
 price REAL, currency TEXT, coupon_text TEXT, conditions_json TEXT NOT NULL,
 source_uri TEXT, source_kind TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS offers_date_asin ON offers(asin, observed_at);
CREATE TABLE IF NOT EXISTS claims (
 claim_id TEXT PRIMARY KEY, criterion_id TEXT NOT NULL REFERENCES ontology_candidates(criterion_id),
 review_id TEXT NOT NULL REFERENCES reviews(record_id),
 dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id), criterion TEXT NOT NULL,
 atom_type TEXT NOT NULL, value_json TEXT, unit TEXT, scenario TEXT, polarity TEXT NOT NULL,
 severity INTEGER, scenario_relevance REAL, duration TEXT, consequence TEXT,
 consequence_kind TEXT NOT NULL, evidence_quote TEXT NOT NULL,
 ontology_status TEXT NOT NULL, model_id TEXT NOT NULL, extractor_version TEXT NOT NULL,
 source_quality_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS claims_criterion ON claims(criterion);
CREATE TABLE IF NOT EXISTS extraction_runs (
 review_id TEXT NOT NULL REFERENCES reviews(record_id), dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
 model_id TEXT NOT NULL, extractor_version TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('processed','empty','failed')),
 claim_count INTEGER NOT NULL DEFAULT 0, error_type TEXT, updated_at TEXT NOT NULL,
 PRIMARY KEY(review_id,model_id,extractor_version)
);
CREATE TABLE IF NOT EXISTS relations (
 relation_id TEXT PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES claims(claim_id),
 from_atom TEXT NOT NULL, to_atom TEXT NOT NULL, kind TEXT NOT NULL,
 condition TEXT, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS product_role_predictions (
 prediction_id TEXT PRIMARY KEY, record_id TEXT NOT NULL REFERENCES products(record_id),
 model_id TEXT NOT NULL, role TEXT NOT NULL, confidence_band TEXT NOT NULL,
 rationale TEXT NOT NULL, evidence_span TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gold_labels (
 label_id TEXT PRIMARY KEY, record_id TEXT NOT NULL, task TEXT NOT NULL,
 expected_json TEXT NOT NULL, annotator TEXT NOT NULL, adjudicated INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL
);
"""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _review_date(row: dict) -> str | None:
    value = row.get("review_date") or row.get("timestamp_iso") or row.get("timestamp")
    if value in (None, ""): return None
    if isinstance(value, (int,float)) or (isinstance(value,str) and value.isdigit()):
        n=float(value)
        if n > 10**12: n /= 1000  # Amazon Reviews 2023 stores Unix milliseconds.
        if n > 10**9:
            try: return datetime.fromtimestamp(n,timezone.utc).date().isoformat()
            except (OverflowError,OSError,ValueError): return None
    return str(value)[:40]


def _bool_int(value):
    if value is None or value == "": return None
    if isinstance(value,str):
        v=value.strip().casefold()
        if v in {"true","1","yes","y"}: return 1
        if v in {"false","0","no","n"}: return 0
    return int(bool(value))


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class _ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


class LearningStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript(SCHEMA)

    def connect(self):
        con = sqlite3.connect(self.path, timeout=30, factory=_ClosingConnection)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def register_dataset(self, dataset_id: str, *, source_name: str, source_version: str,
                         evidence_period: str, category: str, sampling_design: str,
                         snapshot_date: str | None = None, source_uri: str | None = None,
                         source_sha256: str | None = None, license_note: str | None = None) -> None:
        if evidence_period not in {"historical", "current"}:
            raise ValueError("evidence_period deve essere historical o current")
        with self.connect() as con:
            con.execute("""INSERT OR IGNORE INTO datasets
              (dataset_id,source_name,source_version,evidence_period,category,snapshot_date,
               source_uri,source_sha256,sampling_design,license_note,created_at)
              VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
              (dataset_id, source_name, source_version, evidence_period, category, snapshot_date,
               source_uri, source_sha256, sampling_design, license_note, _now()))

    def add_product(self, dataset_id: str, row: dict, *, source_row_id: str) -> str:
        with self.connect() as con:
            return self._add_product_conn(con,dataset_id,row,source_row_id=source_row_id)

    def add_products_batch(self, dataset_id: str, rows: list[tuple[dict,str]]) -> list[str]:
        with self.connect() as con:
            return [self._add_product_conn(con,dataset_id,row,source_row_id=source_id)
                    for row,source_id in rows]

    def _add_product_conn(self, con, dataset_id: str, row: dict, *, source_row_id: str) -> str:
        if not source_row_id:
            raise ValueError("source_row_id obbligatorio per ripresa e provenienza")
        asin = str(row.get("asin") or "").strip().upper() or None
        parent = str(row.get("parent_asin") or "").strip().upper() or None
        title = str(row.get("title") or row.get("name") or "").strip()
        role = classify_product_role(title, str(row.get("description") or ""),
                                     extra_cues=row.get("role_cues"))
        record_id = _sha(f"{dataset_id}\0{source_row_id}\0{asin or ''}")
        con.execute("""INSERT OR IGNORE INTO products
          (record_id,dataset_id,source_row_id,asin,parent_asin,model,title,role,role_confidence,
           role_status,specs_json,category,raw_date,review_count,average_rating,description)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          (record_id,dataset_id,source_row_id,asin,parent,str(row.get("model") or "") or None,
           title,role["role"],role["confidence"],role["status"],_json(row.get("specs") or {}),
           str(row.get("category") or "unknown"),str(row.get("raw_date") or "") or None,
           _as_int(row.get("rating_number") or row.get("review_count")),
           _as_float(row.get("average_rating")),str(row.get("description") or "")))
        return record_id

    def add_role_prediction(self, record_id: str, prediction: dict, *, model_id: str) -> str:
        role = prediction.get("role")
        if role not in {"main_product","accessory","spare_part","bundle","unclear"}:
            role = "unclear"
        conf = prediction.get("confidence_band")
        if conf not in {"low","medium","high"}: conf = "low"
        prediction_id = _sha(f"{record_id}\0{model_id}\0{role}\0{prediction.get('evidence_span')}")
        with self.connect() as con:
            con.execute("""INSERT OR IGNORE INTO product_role_predictions
              (prediction_id,record_id,model_id,role,confidence_band,rationale,evidence_span,status,created_at)
              VALUES (?,?,?,?,?,?,?,?,?)""",
              (prediction_id,record_id,model_id,role,conf,str(prediction.get("rationale") or ""),
               prediction.get("evidence_span"),"model_suggested_needs_human_review",_now()))
        return prediction_id

    def add_gold_label(self, record_id: str, *, task: str, expected: dict,
                       annotator: str, adjudicated: bool = False) -> str:
        if not task.strip() or not annotator.strip():
            raise ValueError("task e annotator obbligatori")
        label_id=_sha(f"{record_id}\0{task}\0{_json(expected)}\0{annotator}\0{_now()}")
        with self.connect() as con:
            label_exists=con.execute("""SELECT 1 FROM products WHERE record_id=? UNION
               SELECT 1 FROM reviews WHERE record_id=? LIMIT 1""",(record_id,record_id)).fetchone()
            if not label_exists: raise KeyError("record gold label non trovato")
            con.execute("""INSERT OR IGNORE INTO gold_labels
              (label_id,record_id,task,expected_json,annotator,adjudicated,created_at)
              VALUES (?,?,?,?,?,?,?)""",
              (label_id,record_id,task,_json(expected),annotator,int(adjudicated),_now()))
        return label_id

    def pending_products(self, dataset_id: str, *, model_id: str, limit: int = 0):
        sql = """SELECT p.record_id,p.title,p.description FROM products p
          WHERE p.dataset_id=? AND NOT EXISTS
          (SELECT 1 FROM product_role_predictions x WHERE x.record_id=p.record_id AND x.model_id=?)
          ORDER BY p.record_id"""
        args = [dataset_id,model_id]
        if limit > 0: sql += " LIMIT ?"; args.append(limit)
        with self.connect() as con:
            return [dict(r) for r in con.execute(sql,args).fetchall()]

    def pending_reviews(self, dataset_id: str, *, model_id: str, extractor_version: str,
                        limit: int = 0, retry_failed: bool = False):
        sql = """SELECT r.record_id,r.text,d.category FROM reviews r
          JOIN datasets d ON d.dataset_id=r.dataset_id
          WHERE r.dataset_id=? AND NOT EXISTS
          (SELECT 1 FROM extraction_runs x WHERE x.review_id=r.record_id AND x.model_id=?
             AND x.extractor_version=? AND (x.status!='failed' OR ?=0))
          ORDER BY r.record_id"""
        args = [dataset_id,model_id,extractor_version,int(retry_failed)]
        if limit > 0: sql += " LIMIT ?"; args.append(limit)
        with self.connect() as con:
            return [dict(r) for r in con.execute(sql,args).fetchall()]

    def compare_records(self, record_id_a: str, record_id_b: str) -> dict:
        with self.connect() as con:
            rows = con.execute("SELECT * FROM products WHERE record_id IN (?,?)", (record_id_a,record_id_b)).fetchall()
        if len(rows) != 2:
            raise KeyError("Record prodotto mancante o identico")
        def as_dict(row):
            x = dict(row); x["specs"] = json.loads(x.pop("specs_json")); return x
        return compare_product_identity(as_dict(rows[0]), as_dict(rows[1]))

    def add_review(self, dataset_id: str, row: dict, *, source_row_id: str,
                   sample_weight: float = 1.0) -> str:
        with self.connect() as con:
            return self._add_review_conn(con,dataset_id,row,source_row_id=source_row_id,
                                         sample_weight=sample_weight)

    def add_reviews_batch(self, dataset_id: str, rows: list[tuple[dict,str,float]]) -> list[str]:
        """Insert a bounded batch in one transaction; each source record remains stored."""
        with self.connect() as con:
            return [self._add_review_conn(con,dataset_id,row,source_row_id=source_id,
                                          sample_weight=weight)
                    for row,source_id,weight in rows]

    def _add_review_conn(self, con, dataset_id: str, row: dict, *, source_row_id: str,
                         sample_weight: float) -> str:
        if not source_row_id:
            raise ValueError("source_row_id obbligatorio")
        if sample_weight <= 0:
            raise ValueError("sample_weight deve essere positivo")
        asin = str(row.get("asin") or "").strip().upper() or None
        parent = str(row.get("parent_asin") or "").strip().upper() or None
        text = str(row.get("text") or "")
        text_hash = stable_hash(text)
        reviewer = hash_reviewer(row.get("user_id"))
        raw_ts = row.get("timestamp")
        date = _review_date(row)
        record_id = _sha(f"{dataset_id}\0{source_row_id}")
        prior = None
        if asin and text.strip():
            if reviewer:
                prior = con.execute("""SELECT record_id,review_date FROM reviews
                   WHERE dataset_id=? AND asin=? AND reviewer_hash=? AND text_hash=?
                   ORDER BY record_id LIMIT 1""",
                   (dataset_id,asin,reviewer,text_hash)).fetchone()
            else:
                prior = con.execute("""SELECT record_id FROM reviews WHERE dataset_id=?
                   AND asin=? AND text_hash=? ORDER BY record_id LIMIT 1""",
                   (dataset_id,asin,text_hash)).fetchone()
        duplicate_status = "independent"
        duplicate_of = None
        if prior:
            if reviewer:
                duplicate_status = "same_reviewer_repeated_text"
                duplicate_of = prior["record_id"]
                if str(prior["review_date"] or "") == str(date or ""):
                    duplicate_status = "same_reviewer_exact_text_same_date"
            else:
                duplicate_status = "possible_duplicate_reviewer_unknown"
                duplicate_of = prior["record_id"]
        rating = row.get("rating")
        try: rating = float(rating) if rating is not None else None
        except (TypeError, ValueError): rating = None
        verified = _bool_int(row.get("verified_purchase"))
        con.execute("""INSERT OR IGNORE INTO reviews
          (record_id,dataset_id,source_row_id,asin,parent_asin,reviewer_hash,review_date,
           raw_timestamp,rating,verified_purchase,title,text,text_hash,duplicate_status,
           duplicate_of,sample_weight)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          (record_id,dataset_id,source_row_id,asin,parent,reviewer,str(date or "") or None,
           str(raw_ts or "") or None,rating,verified,str(row.get("title") or ""),text,
           text_hash,duplicate_status,duplicate_of,float(sample_weight)))
        return record_id

    def add_offer(self, dataset_id: str, *, offer_id: str, asin: str, observed_at: str,
                  evidence_period: str, price: float | None, currency: str,
                  source_uri: str, source_kind: str, coupon_text: str | None = None,
                  conditions: dict | None = None) -> None:
        if evidence_period not in {"historical", "current"}:
            raise ValueError("evidence_period deve essere historical o current")
        if not observed_at or "T" not in observed_at:
            raise ValueError("observed_at ISO 8601 obbligatorio")
        with self.connect() as con:
            dataset = con.execute("SELECT evidence_period FROM datasets WHERE dataset_id=?",(dataset_id,)).fetchone()
            if not dataset:
                raise KeyError("dataset non registrato")
            if dataset["evidence_period"] != evidence_period:
                raise ValueError("offerte correnti e storiche richiedono dataset separati")
            con.execute("""INSERT OR IGNORE INTO offers
              (offer_id,dataset_id,asin,observed_at,evidence_period,price,currency,coupon_text,
               conditions_json,source_uri,source_kind) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
              (offer_id,dataset_id,asin.upper(),observed_at,evidence_period,price,currency,
               coupon_text,_json(conditions or {}),source_uri,source_kind))

    def add_extraction(self, review_id: str, dataset_id: str, raw: str | dict, *,
                       model_id: str, extractor_version: str,
                       source_quality: dict | None = None) -> tuple[int,int]:
        with self.connect() as con:
            row = con.execute("SELECT text,asin,parent_asin FROM reviews WHERE record_id=? AND dataset_id=?",
                              (review_id,dataset_id)).fetchone()
            if not row:
                raise KeyError("review non presente nello store")
            bundle = validate_extraction(raw, row["text"])
            dataset = con.execute("SELECT category FROM datasets WHERE dataset_id=?",(dataset_id,)).fetchone()
            inserted_claims = inserted_relations = 0
            for i, c in enumerate(bundle["claims"]):
                claim_id = _sha(f"{review_id}\0{c['atom'].casefold()}\0{i}\0{model_id}\0{extractor_version}")
                normalized = " ".join(c["atom"].casefold().split())
                criterion_id = _sha(f"{str(dataset['category']).casefold()}\0{normalized}")
                con.execute("""INSERT OR IGNORE INTO ontology_candidates
                  (criterion_id,category,label,normalized_label,ontology_version,status,
                   first_seen_dataset,first_seen_review,first_seen_at)
                  VALUES (?,?,?,?,?,?,?,?,?)""",
                  (criterion_id,dataset["category"],c["atom"],normalized,"open-v1","candidate",
                   dataset_id,review_id,_now()))
                con.execute("""INSERT OR IGNORE INTO claims
                  (claim_id,criterion_id,review_id,dataset_id,criterion,atom_type,value_json,unit,scenario,
                   polarity,severity,scenario_relevance,duration,consequence,consequence_kind,
                   evidence_quote,ontology_status,model_id,extractor_version,source_quality_json,created_at)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (claim_id,criterion_id,review_id,dataset_id,c["atom"],c["type"],_json(c.get("value")),c.get("unit"),
                   c.get("scenario"),c["polarity"],c.get("severity_1_to_5"),
                   c.get("scenario_relevance_0_to_1"),c.get("duration"),c.get("consequence"),
                   c["consequence_kind"],c["evidence_quote"],c["ontology_status"],model_id,
                   extractor_version,_json(source_quality or {}),_now()))
                inserted_claims += con.execute("SELECT changes()").fetchone()[0]
                for j, r in enumerate(bundle["relations"]):
                    if r["from_atom"].casefold() != c["atom"].casefold():
                        continue
                    relation_id = _sha(f"{claim_id}\0{r['from_atom']}\0{r['to_atom']}\0{r['kind']}\0{j}")
                    con.execute("""INSERT OR IGNORE INTO relations
                      (relation_id,claim_id,from_atom,to_atom,kind,condition,status)
                      VALUES (?,?,?,?,?,?,?)""",
                      (relation_id,claim_id,r["from_atom"],r["to_atom"],r["kind"],r.get("condition"),r["status"]))
                    inserted_relations += con.execute("SELECT changes()").fetchone()[0]
            status = "processed" if bundle["claims"] else "empty"
            con.execute("""INSERT INTO extraction_runs
              (review_id,dataset_id,model_id,extractor_version,status,claim_count,updated_at)
              VALUES (?,?,?,?,?,?,?) ON CONFLICT(review_id,model_id,extractor_version)
              DO UPDATE SET status=excluded.status,claim_count=excluded.claim_count,
                            error_type=NULL,updated_at=excluded.updated_at""",
              (review_id,dataset_id,model_id,extractor_version,status,len(bundle["claims"]),_now()))
            return inserted_claims, inserted_relations

    def decide_ontology_candidate(self, criterion_id: str, *, status: str, decided_by: str,
                                  rationale: str, canonical_id: str | None = None) -> None:
        if status not in {"accepted","rejected","merged","candidate"}:
            raise ValueError("stato ontologia non valido")
        with self.connect() as con:
            row=con.execute("SELECT status FROM ontology_candidates WHERE criterion_id=?",(criterion_id,)).fetchone()
            if not row: raise KeyError("criterio candidato non trovato")
            decision_id=_sha(f"{criterion_id}\0{row['status']}\0{status}\0{_now()}\0{decided_by}")
            con.execute("""INSERT INTO ontology_decisions
              (decision_id,criterion_id,from_status,to_status,canonical_id,rationale,decided_by,created_at)
              VALUES (?,?,?,?,?,?,?,?)""",
              (decision_id,criterion_id,row["status"],status,canonical_id,rationale,decided_by,_now()))
            con.execute("UPDATE ontology_candidates SET status=?,canonical_id=?,resolution_note=? WHERE criterion_id=?",
              (status,canonical_id,rationale,criterion_id))

    def ontology_report(self, dataset_id: str | None = None) -> list[dict]:
        sql="SELECT * FROM ontology_candidates"; args=()
        if dataset_id:
            sql += " WHERE first_seen_dataset=?"; args=(dataset_id,)
        sql += " ORDER BY category,normalized_label"
        with self.connect() as con:
            return [dict(r) for r in con.execute(sql,args).fetchall()]

    def mark_extraction_failed(self, review_id: str, dataset_id: str, *,
                               model_id: str, extractor_version: str, error_type: str) -> None:
        with self.connect() as con:
            con.execute("""INSERT OR REPLACE INTO extraction_runs
              (review_id,dataset_id,model_id,extractor_version,status,claim_count,error_type,updated_at)
              VALUES (?,?,?,?,?,?,?,?)""",
              (review_id,dataset_id,model_id,extractor_version,"failed",0,error_type,_now()))

    def quality_summary(self, dataset_id: str | None = None) -> dict:
        where, args = (" WHERE dataset_id=?", (dataset_id,)) if dataset_id else ("", ())
        with self.connect() as con:
            def count(table):
                return con.execute(f"SELECT COUNT(*) FROM {table}{where}",args).fetchone()[0]
            review_n, product_n, offer_n, claim_n = (count(t) for t in ("reviews","products","offers","claims"))
            duplicates = {r[0]:r[1] for r in con.execute(
                f"SELECT duplicate_status,COUNT(*) FROM reviews{where} GROUP BY duplicate_status",args)}
            missing = {"asin":0,"review_date":0,"rating":0,"product_parent_asin":0,
                       "product_role_unclear":0,"product_variant_link_unresolved":product_n}
            if review_n:
                row=con.execute(f"SELECT SUM(asin IS NULL),SUM(review_date IS NULL),SUM(rating IS NULL) FROM reviews{where}",args).fetchone()
                missing.update(dict(zip(("asin","review_date","rating"),row)))
            if product_n:
                missing["product_parent_asin"]=con.execute(f"SELECT SUM(parent_asin IS NULL) FROM products{where}",args).fetchone()[0]
                missing["product_role_unclear"]=con.execute(f"SELECT SUM(role='unclear') FROM products{where}",args).fetchone()[0]
            role_counts={r[0]:r[1] for r in con.execute(f"SELECT role,COUNT(*) FROM products{where} GROUP BY role",args)}
            popularity=con.execute(f"SELECT MIN(review_count),MAX(review_count),AVG(review_count),COUNT(review_count) FROM products{where}",args).fetchone()
            role_prediction_n=con.execute(f"SELECT COUNT(*) FROM product_role_predictions WHERE record_id IN (SELECT record_id FROM products{where})",args).fetchone()[0]
            if dataset_id:
                ds=con.execute("SELECT * FROM datasets WHERE dataset_id=?",(dataset_id,)).fetchone()
                periods={ds["evidence_period"]:1} if ds else {}
                labels=con.execute("""SELECT COUNT(*) FROM gold_labels l WHERE l.record_id IN
                  (SELECT record_id FROM reviews WHERE dataset_id=? UNION SELECT record_id FROM products WHERE dataset_id=?)""",(dataset_id,dataset_id)).fetchone()[0]
                extraction_status={r[0]:r[1] for r in con.execute("SELECT status,COUNT(*) FROM extraction_runs WHERE dataset_id=? GROUP BY status",(dataset_id,))}
                eval_rows=con.execute("""SELECT p.model_id,json_extract(l.expected_json,'$.role') AS gold,p.role
                  FROM gold_labels l JOIN product_role_predictions p ON p.record_id=l.record_id
                  JOIN products pr ON pr.record_id=p.record_id
                  WHERE pr.dataset_id=? AND l.task='product_role' AND l.adjudicated=1""",(dataset_id,)).fetchall()
            else:
                periods={r[0]:r[1] for r in con.execute("SELECT evidence_period,COUNT(*) FROM datasets GROUP BY evidence_period")}
                labels=con.execute("SELECT COUNT(*) FROM gold_labels").fetchone()[0]
                extraction_status={r[0]:r[1] for r in con.execute("SELECT status,COUNT(*) FROM extraction_runs GROUP BY status")}
                eval_rows=con.execute("""SELECT p.model_id,json_extract(l.expected_json,'$.role') AS gold,p.role
                  FROM gold_labels l JOIN product_role_predictions p ON p.record_id=l.record_id
                  WHERE l.task='product_role' AND l.adjudicated=1""").fetchall()
            from .metrics import categorical_metrics
            evaluation={}
            by_model={}
            for r in eval_rows:
                if r["gold"]: by_model.setdefault(r["model_id"],[[],[]]); by_model[r["model_id"]][0].append(r["gold"]); by_model[r["model_id"]][1].append(r["role"])
            for model_id,(gold,predicted) in by_model.items(): evaluation[model_id]=categorical_metrics(gold,predicted)
            ontology_n=con.execute("SELECT COUNT(*) FROM ontology_candidates" + (" WHERE first_seen_dataset=?" if dataset_id else ""),args if dataset_id else ()).fetchone()[0]
        return {"dataset_id":dataset_id,"products":product_n,"reviews":review_n,"offers":offer_n,
                "claims":claim_n,"review_duplicate_status_counts":duplicates,"missingness_counts":missing,
                "proposed_product_role_counts":role_counts,
                "local_role_predictions":role_prediction_n,"local_extraction_run_status":extraction_status,
                "open_ontology_candidates":ontology_n,
                "historical_review_count_distribution":{"min":popularity[0],"max":popularity[1],
                  "mean":popularity[2],"n":popularity[3]},
                "datasets_by_evidence_period":periods,"gold_label_n":labels,
                "role_classification_eval_on_adjudicated_gold":evaluation,
                "model_accuracy_state":"unmeasured_no_adjudicated_gold" if not evaluation else "computed_on_adjudicated_gold_only",
                "claim_quality_note":"No gold labels means extraction accuracy is unverified; counts are not quality."}

    def evidence_metrics(self, dataset_id: str) -> dict:
        from .metrics import aggregate_claims, ratings_by_product
        with self.connect() as con:
            docs=con.execute("SELECT record_id,sample_weight FROM reviews WHERE dataset_id=?",(dataset_id,)).fetchall()
            source=con.execute("SELECT evidence_period FROM datasets WHERE dataset_id=?",(dataset_id,)).fetchone()
            if not source: raise KeyError("dataset non registrato")
            raw=con.execute("""SELECT c.*,c.review_id AS review_record_id,d.source_name
              FROM claims c JOIN datasets d ON d.dataset_id=c.dataset_id WHERE c.dataset_id=?""",(dataset_id,)).fetchall()
            ratings=con.execute("SELECT asin,rating FROM reviews WHERE dataset_id=?",(dataset_id,)).fetchall()
        weights={r["record_id"]:float(r["sample_weight"]) for r in docs}
        claims=[]
        for r in raw:
            x=dict(r); x["atom"]=x["criterion"]
            x["severity_1_to_5"]=x["severity"]
            x["scenario_relevance_0_to_1"]=x["scenario_relevance"]
            x["source_type"]=source["evidence_period"]+"_customer_review"; claims.append(x)
        return {"evidence_period":source["evidence_period"],
                "eligible_review_documents":len(docs),
                "criteria":aggregate_claims(claims,eligible_documents=len(docs),document_weights=weights),
                "customer_ratings_by_product":ratings_by_product([dict(r) for r in ratings]),
                "separation_note":"mention frequency, scenario importance, customer ratings and evidence coverage are separate fields; no total product quality score is computed"}


def _as_int(value):
    try: return int(value) if value not in (None, "") else None
    except (TypeError, ValueError): return None


def _as_float(value):
    try: return float(value) if value not in (None, "") else None
    except (TypeError, ValueError): return None
