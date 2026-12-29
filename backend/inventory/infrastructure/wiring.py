"""Compose the inventory ports for one database session (the composition point used by router and api)."""
from dataclasses import dataclass

from .food_knowledge_adapter import FoodKnowledgeAdapter, ReferenceCatalogAdapter
from .repository import SqlStockBatchRepository


@dataclass(frozen=True)
class Services:
    repo: SqlStockBatchRepository
    knowledge: FoodKnowledgeAdapter
    refs: ReferenceCatalogAdapter


def services(session) -> Services:
    return Services(SqlStockBatchRepository(session), FoodKnowledgeAdapter(), ReferenceCatalogAdapter(session))
