"""Local, category-agnostic learning from historical product evidence.

This package never calls hosted LLM APIs. Optional extraction uses a local
Transformers model; raw inputs and their provenance remain in the local store.
"""

from .identity import classify_product_role, compare_product_identity, review_duplicate_status
from .sampling import stratified_product_sample
from .store import LearningStore

__all__ = [
    "LearningStore",
    "classify_product_role",
    "compare_product_identity",
    "review_duplicate_status",
    "stratified_product_sample",
]
