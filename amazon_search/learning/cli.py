"""CLI for append-only historical/current imports and quality reports."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .ingest import ingest_file
from .batch import classify_pending_products, extract_pending_reviews
from .semantics import LocalTransformersExtractor
from .store import LearningStore


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local evidence store for any Amazon product category")
    subs = parser.add_subparsers(dest="command", required=True)
    imp = subs.add_parser("import", help="Import JSONL/CSV/Parquet without changing source")
    imp.add_argument("--source", required=True)
    imp.add_argument("--db", required=True)
    imp.add_argument("--dataset-id", required=True)
    imp.add_argument("--source-name", required=True)
    imp.add_argument("--source-version", required=True)
    imp.add_argument("--category", required=True, help="Use 'unknown' for neutral cross-category ingestion")
    imp.add_argument("--kind", required=True, choices=["product","review"])
    imp.add_argument("--period", required=True, choices=["historical","current"])
    imp.add_argument("--sampling-design", default="full_source; inclusion design not declared")
    imp.add_argument("--snapshot-date")
    imp.add_argument("--source-uri")
    imp.add_argument("--license-note")
    imp.add_argument("--max-rows", type=int)
    ext = subs.add_parser("extract", help="Extract atoms/relations with explicit local open model")
    ext.add_argument("--db",required=True); ext.add_argument("--dataset-id",required=True)
    ext.add_argument("--model",required=True); ext.add_argument("--limit",type=int,default=0)
    ext.add_argument("--max-new-tokens",type=int,default=700); ext.add_argument("--download-model",action="store_true")
    ext.add_argument("--retry-failed",action="store_true")
    cls = subs.add_parser("classify", help="Suggest product/accessory/spare/bundle labels with local model")
    cls.add_argument("--db",required=True); cls.add_argument("--dataset-id",required=True)
    cls.add_argument("--model",required=True); cls.add_argument("--limit",type=int,default=0)
    cls.add_argument("--max-new-tokens",type=int,default=180); cls.add_argument("--download-model",action="store_true")
    rep = subs.add_parser("report", help="Write structural quality counts; no labels means no accuracy score")
    rep.add_argument("--db", required=True)
    rep.add_argument("--dataset-id")
    rep.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    store = LearningStore(args.db)
    if args.command == "import":
        result = ingest_file(args.source,store,dataset_id=args.dataset_id,
          source_name=args.source_name,source_version=args.source_version,
          evidence_period=args.period,category=args.category,record_kind=args.kind,
          sampling_design=args.sampling_design,snapshot_date=args.snapshot_date,
          source_uri=args.source_uri,license_note=args.license_note,max_rows=args.max_rows)
    elif args.command == "report":
        result = store.quality_summary(args.dataset_id)
        result["report_kind"] = "structural_audit_not_model_accuracy"
        if args.dataset_id:
            result["evidence_metrics"] = store.evidence_metrics(args.dataset_id)
    elif args.command == "extract":
        model = LocalTransformersExtractor(args.model,local_files_only=not args.download_model,
                                           max_new_tokens=args.max_new_tokens)
        result = extract_pending_reviews(store,args.dataset_id,model,model_id=args.model,
          extractor_version="open-claims-v1",limit=args.limit,retry_failed=args.retry_failed)
    else:
        model = LocalTransformersExtractor(args.model,local_files_only=not args.download_model,
                                           max_new_tokens=args.max_new_tokens)
        result = classify_pending_products(store,args.dataset_id,model,model_id=args.model,limit=args.limit)
    output = Path(args.output); output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
