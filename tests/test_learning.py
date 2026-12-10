"""Adversarial checks for multi-category historical learning core."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))

from amazon_search.learning.identity import (classify_product_role, compare_product_identity,
    hash_reviewer, review_duplicate_status)
from amazon_search.learning.metrics import aggregate_claims, ratings_by_product
from amazon_search.learning.sampling import stratified_product_sample
from amazon_search.learning.semantics import validate_extraction
from amazon_search.learning.store import LearningStore


class TestRoleAndVariantIdentity(unittest.TestCase):
    def test_role_suggestions_cover_main_accessory_spare_bundle_and_unknown(self):
        self.assertEqual(classify_product_role("USB-C charger 65W")['role'],"main_product")
        self.assertEqual(classify_product_role("Protective case for a camera")['role'],"accessory")
        self.assertEqual(classify_product_role("Replacement battery for laptop")['role'],"spare_part")
        self.assertEqual(classify_product_role("Pack of 3 filters")['role'],"bundle")
        self.assertEqual(classify_product_role("Model XZ-17")['role'],"unclear")
        self.assertTrue(all(classify_product_role(x)['status']=="suggested_needs_review"
                            for x in ("USB-C charger 65W","Model XZ-17")))

    def test_role_suggestions_generalize_to_sleep_products(self):
        self.assertEqual(classify_product_role("Cuscino in gel refrigerante per letto")['role'],"main_product")
        self.assertEqual(classify_product_role("Cuscino in gel per sedia da ufficio")['role'],"main_product")
        self.assertEqual(classify_product_role("Federa rinfrescante per cuscino")['role'],"accessory")
        self.assertEqual(classify_product_role("Tappetino refrigerante per cuscino")['role'],"accessory")

    def test_parent_asin_groups_family_but_does_not_merge_variants(self):
        a={"asin":"A1","parent_asin":"P1","model":"Lamp X","specs":{"size":"small"}}
        b={"asin":"A2","parent_asin":"P1","model":"Lamp X","specs":{"size":"large"}}
        self.assertFalse(compare_product_identity(a,b)["merge"])
        self.assertEqual(compare_product_identity(a,b)["relation"],"same_parent_family")
        self.assertTrue(compare_product_identity({"asin":"A1"},{"asin":"A1"})["merge"])
        c={"asin":"A3","model":"Lamp X","specs":{"size":"small"}}
        self.assertFalse(compare_product_identity(a,c)["merge"])


class TestReviewIntegrityAndSampling(unittest.TestCase):
    def test_duplicate_detection_never_discards_independent_reviewers(self):
        base={"asin":"A1","text":"Battery lasts two hours","review_date":"2025-01-01"}
        a={**base,"user_id":"reviewer-a"}
        self.assertEqual(review_duplicate_status(a,{**base,"user_id":"reviewer-b"}),"independent")
        row={**a,"source_row_id":"same-row"}
        self.assertEqual(review_duplicate_status(row,{**row}),"same_source_row")
        self.assertEqual(review_duplicate_status({**base,"user_id":"reviewer-a"},a),
                         "same_reviewer_exact_text_same_date")
        self.assertEqual(review_duplicate_status(base,base),"possible_duplicate_reviewer_unknown")
        self.assertNotEqual(hash_reviewer("reviewer-a"),"reviewer-a")

    def test_balanced_sample_includes_low_and_high_popularity(self):
        products=[{"asin":f"A{i}","category":"Tools","rating_number":count,
                   "average_rating":4.2} for i,count in enumerate([1,4,50,900,50000,900000])]
        picked=stratified_product_sample(products,4,seed=11)
        buckets={p["sample_stratum"][1] for p in picked}
        self.assertGreaterEqual(len(buckets),2,picked)
        self.assertTrue(all(p["sample_weight"] >= 1 for p in picked))
        self.assertEqual(picked,stratified_product_sample(products,4,seed=11))


class TestSemanticClaimsAndSeparateMetrics(unittest.TestCase):
    def test_open_criterion_condition_duration_consequence_and_relation(self):
        review="After six months the hinge cracked; daily folding made opening the lid impossible."
        raw={"claims":[
            {"atom":"hinge fatigue","type":"defect","polarity":"negative","severity_1_to_5":5,
             "scenario_relevance_0_to_1":0.9,"duration":"six months","scenario":"daily folding",
             "consequence":"lid could not open","consequence_kind":"reported",
             "evidence_quote":"After six months the hinge cracked"},
            {"atom":"daily folding","type":"context","polarity":"neutral",
             "evidence_quote":"daily folding made opening the lid impossible"}],
            "relations":[{"from_atom":"daily folding","to_atom":"hinge fatigue",
              "kind":"CAUSE_HYPOTHESIS","condition":"daily use","status":"hypothesis"}]}
        out=validate_extraction(json.dumps(raw),review)
        self.assertEqual(out["claims"][0]["ontology_status"],"open_candidate")
        self.assertEqual(out["claims"][0]["severity_1_to_5"],5)
        self.assertEqual(out["claims"][0]["duration"],"six months")
        self.assertEqual(len(out["relations"]),1)
        raw["claims"][0]["evidence_quote"]="a quote not in the review"
        retained=validate_extraction(raw,review)["claims"]
        self.assertEqual(len(retained),1)
        self.assertEqual(retained[0]["atom"],"daily folding")

    def test_frequency_importance_sentiment_and_stars_are_independent(self):
        claims=[]
        for i in range(8):
            claims.append({"atom":"minor packaging issue","review_record_id":f"r{i}",
                           "polarity":"negative","severity_1_to_5":1,
                           "scenario_relevance_0_to_1":0.1,"source_type":"historical_review"})
        claims.append({"atom":"battery thermal shutdown","review_record_id":"rare",
                       "polarity":"negative","severity_1_to_5":5,
                       "scenario_relevance_0_to_1":1.0,"source_type":"historical_review"})
        out={x["criterion"]:x for x in aggregate_claims(claims,eligible_documents=10)}
        common,rare=out["minor packaging issue"],out["battery thermal shutdown"]
        self.assertGreater(common["mention_frequency_unweighted"],rare["mention_frequency_unweighted"])
        self.assertGreater(rare["importance_scenario_mean"],common["importance_scenario_mean"])
        self.assertFalse(rare["mention_frequency_is_importance"])
        ratings=ratings_by_product([{"asin":"A","rating":5},{"asin":"B","rating":2}])
        self.assertNotIn("technical_quality",ratings[0])


class TestPersistentProvenance(unittest.TestCase):
    def test_history_current_are_separate_and_original_reviews_retained(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=LearningStore(Path(tmp)/"learning.sqlite")
            for ds,period in (("h","historical"),("c","current")):
                store.register_dataset(ds,source_name="fixture",source_version="1",evidence_period=period,
                    category="portable appliances",sampling_design="stratified test")
            p=store.add_product("h",{"asin":"A1","parent_asin":"P1","title":"Portable lamp",
                "model":"L1","specs":{"power":"5W"},"review_count":10},source_row_id="p0")
            r1=store.add_review("h",{"asin":"A1","parent_asin":"P1","user_id":"u1",
                "timestamp":1704067200000,"rating":4,"verified_purchase":"false",
                "text":"Battery lasted two hours."},source_row_id="r0")
            r2=store.add_review("h",{"asin":"A1","parent_asin":"P1","user_id":"u2",
                "timestamp":1704067200000,"rating":4,"verified_purchase":False,
                "text":"Battery lasted two hours."},source_row_id="r1")
            r3=store.add_review("h",{"asin":"A1","parent_asin":"P1","user_id":"u1",
                "timestamp":1704067200000,"rating":2,"text":"Battery lasted two hours."},source_row_id="r2")
            self.assertNotEqual(r1,r2); self.assertNotEqual(r2,r3)
            with store.connect() as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM reviews WHERE dataset_id='h'").fetchone()[0],3)
                self.assertEqual(con.execute("SELECT verified_purchase FROM reviews WHERE record_id=?",(r1,)).fetchone()[0],0)
                self.assertEqual(con.execute("SELECT review_date FROM reviews WHERE record_id=?",(r1,)).fetchone()[0],"2024-01-01")
                dup=con.execute("SELECT duplicate_status FROM reviews WHERE record_id=?",(r2,)).fetchone()[0]
                self.assertEqual(dup,"independent")
                dup3=con.execute("SELECT duplicate_status FROM reviews WHERE record_id=?",(r3,)).fetchone()[0]
                self.assertEqual(dup3,"same_reviewer_exact_text_same_date")
            with self.assertRaises(ValueError):
                store.add_offer("h",offer_id="bad",asin="A1",observed_at="2026-12-09T10:00:00Z",
                    evidence_period="current",price=20,currency="EUR",source_uri="",source_kind="web")
            store.add_offer("c",offer_id="live",asin="A1",observed_at="2026-12-09T10:00:00Z",
                evidence_period="current",price=20,currency="EUR",source_uri="fixture",source_kind="manual")
            claim={"claims":[{"atom":"battery thermal shutdown","type":"defect","polarity":"negative",
                "severity_1_to_5":5,"scenario_relevance_0_to_1":1.0,"duration":"two hours",
                "consequence":"device stops","consequence_kind":"reported",
                "evidence_quote":"Battery lasted two hours."}],"relations":[]}
            self.assertEqual(store.add_extraction(r1,"h",claim,model_id="fake-local",extractor_version="v1"),(1,0))
            self.assertEqual(store.ontology_report("h")[0]["status"],"candidate")
            report=store.quality_summary("h")
            self.assertEqual(report["reviews"],3)
            self.assertEqual(report["gold_label_n"],0)
            self.assertEqual(report["model_accuracy_state"],"unmeasured_no_adjudicated_gold")
            self.assertEqual(store.evidence_metrics("h")["evidence_period"],"historical")
            criteria=store.evidence_metrics("h")["criteria"]
            self.assertEqual(criteria[0]["criterion"],"battery thermal shutdown")
            self.assertEqual(criteria[0]["importance_scenario_mean"],1.0)

    def test_batch_failure_is_checkpointed_and_retry_can_succeed(self):
        from amazon_search.learning.batch import extract_pending_reviews, classify_pending_products
        class Bad:
            def extract(self,*args): raise RuntimeError("failed")
            def classify_product(self,*args): raise RuntimeError("failed")
        class Good:
            def extract(self,*args): return {"claims":[],"relations":[]}
        with tempfile.TemporaryDirectory() as tmp:
            store=LearningStore(Path(tmp)/"test.sqlite")
            store.register_dataset("h",source_name="fixture",source_version="1",evidence_period="historical",category="test",sampling_design="fixture")
            store.add_product("h",{"title":"A lamp"},source_row_id="p")
            store.add_review("h",{"text":"No useful details"},source_row_id="r")
            self.assertEqual(classify_pending_products(store,"h",Bad(),model_id="m")["failed"],1)
            args=dict(model_id="m",extractor_version="v1")
            self.assertEqual(extract_pending_reviews(store,"h",Bad(),**args)["failed"],1)
            self.assertEqual(extract_pending_reviews(store,"h",Good(),**args)["attempted"],0)
            self.assertEqual(extract_pending_reviews(store,"h",Good(),retry_failed=True,**args)["empty"],1)
            self.assertEqual(store.quality_summary("h")["local_extraction_run_status"],{"empty":1})


if __name__ == "__main__":
    unittest.main()
