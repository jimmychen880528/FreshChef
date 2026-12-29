"""Creating a StockBatch: alias merge, default dates and storage, expiry estimation, reference checks."""
from datetime import date

from .errors import EstimateOutOfRange, UnknownCatalogEntry, UnknownOrInactiveCategory
from .expiry import estimate_expiry
from .ports import FoodKnowledge, ReferenceCatalog
from .stock_batch import StockBatch


def check_references(refs: ReferenceCatalog, values, existing_categories=()):
    """catalog_id must exist; every category must exist and be active (unless the batch already has it)."""
    if values.get("catalog_id") is not None and not refs.catalog_exists(values["catalog_id"]):
        raise UnknownCatalogEntry()
    for category_id in values.get("category_ids", []):
        exists, active = refs.category_state(category_id)
        if not exists or (not active and category_id not in existing_categories):
            raise UnknownOrInactiveCategory()


def register(owner_id, values, source, *, knowledge: FoodKnowledge, refs: ReferenceCatalog,
             today: date, remaining, estimate_missing=None):
    """Build the batch to add, or return the existing batch an alias should merge into.

    ``remaining`` is a callable returning the owner's remaining batches (expiry, id order); it is only
    called when an alias could merge. Returns (batch, is_new).
    """
    values = dict(values)
    shelf_life = values.get("shelf_life")
    normalized = knowledge.normalize(values["name"])
    canonical_name = knowledge.canonical(normalized)
    if canonical_name != normalized and values.get("expiry_date") is None:
        # An alias recognized from intake must not create a second stock entry when its canonical food
        # is already present. An explicitly supplied expiry identifies a separate batch and is kept.
        match = next((b for b in remaining() if knowledge.canonical(b.name) == canonical_name), None)
        if match is not None:
            return match, False
    if values.get("purchase_date") is None:
        values["purchase_date"] = today
    if values.get("storage") is None and estimate_missing is not False:
        food = knowledge.food_for(values["name"])
        if food is not None:
            values["storage"] = food["default_storage"]
    should_estimate = estimate_missing is not False
    if values.get("expiry_date") is None and should_estimate:
        try:
            suggestion = estimate_expiry(knowledge, values["name"], values.get("storage"),
                                         values["purchase_date"], values.get("opened_date"), shelf_life)
        except OverflowError:
            raise EstimateOutOfRange() from None
        values["expiry_date"] = suggestion["estimated_date"]
        values["expiry_source"] = "estimated" if suggestion["estimated_date"] else "unknown"
    elif (estimate_missing is not False and values.get("expiry_date") is not None
          and values.get("expiry_source", "unknown") == "unknown"):
        values["expiry_source"] = "label"
    check_references(refs, values)
    categories = values.pop("category_ids", [])
    return StockBatch(owner_id=owner_id, batch_source=source, category_ids=list(categories), **values), True
