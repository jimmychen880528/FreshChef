"""SQLAlchemy implementation of the StockBatchRepository port."""
from datetime import date

from sqlalchemy import delete, select, text

from ...kernel.clock import today_tw
from ..domain.stock_batch import StockBatch
from . import mapper
from .models import Ingredient, IngredientCategory


class SqlStockBatchRepository:
    def __init__(self, session):
        self.session = session

    def _categories(self, ids):
        result = {i: [] for i in ids}
        for start in range(0, len(ids), 500):
            query = (select(IngredientCategory.ingredient_id, IngredientCategory.category_id)
                     .where(IngredientCategory.ingredient_id.in_(ids[start:start + 500]))
                     .order_by(IngredientCategory.category_id))
            for ingredient_id, category_id in self.session.execute(query):
                result[ingredient_id].append(category_id)
        return result

    def get(self, owner_id, batch_id, *, for_update=False):
        stmt = select(Ingredient).where(Ingredient.id == batch_id, Ingredient.user_id == owner_id,
                                        Ingredient.deleted_at.is_(None))
        row = self.session.scalar(stmt.with_for_update() if for_update else stmt)
        if row is None:
            return None
        return mapper.to_domain(row, self._categories([row.id])[row.id])

    def remaining(self, owner_id, *, include_expired=True, today: date | None = None) -> list[StockBatch]:
        today = today or today_tw()
        rows = list(self.session.scalars(select(Ingredient).where(
            Ingredient.user_id == owner_id, Ingredient.deleted_at.is_(None),
            Ingredient.stock_status == "remaining")))
        if not include_expired:
            rows = [row for row in rows if row.expiry_date is None or row.expiry_date >= today]
        rows.sort(key=lambda row: (row.expiry_date is None, row.expiry_date or today, row.id))
        cats = self._categories([row.id for row in rows])
        return [mapper.to_domain(row, cats[row.id]) for row in rows]

    def expiring(self, owner_id, cutoff: date) -> list[StockBatch]:
        """Remaining batches with a known expiry on or before ``cutoff`` (already expired ones included), by id."""
        rows = list(self.session.scalars(select(Ingredient).where(
            Ingredient.user_id == owner_id, Ingredient.deleted_at.is_(None),
            Ingredient.stock_status == "remaining", Ingredient.expiry_date.is_not(None),
            Ingredient.expiry_date <= cutoff).order_by(Ingredient.id)))
        return [mapper.to_domain(row, []) for row in rows]

    def labelled_in_window(self, owner_id, start: date, today: date) -> list[StockBatch]:
        """Remaining batches with a label expiry on/after max(start, today), bought on or before today, by expiry."""
        rows = list(self.session.scalars(select(Ingredient).where(
            Ingredient.user_id == owner_id, Ingredient.deleted_at.is_(None),
            Ingredient.stock_status == "remaining", Ingredient.expiry_source == "label",
            Ingredient.expiry_date >= max(start, today),
            (Ingredient.purchase_date.is_(None) | (Ingredient.purchase_date <= today))
        ).order_by(Ingredient.expiry_date, Ingredient.id)))
        return [mapper.to_domain(row, []) for row in rows]

    def names_expiring_between(self, owner_id, low: date, high: date) -> list[str]:
        """Names of remaining batches expiring within [low, high], soonest first (duplicates kept)."""
        return list(self.session.scalars(select(Ingredient.name).where(
            Ingredient.user_id == owner_id, Ingredient.deleted_at.is_(None),
            Ingredient.stock_status == "remaining",
            Ingredient.expiry_date.between(low, high)).order_by(Ingredient.expiry_date, Ingredient.id)))

    def add(self, batch: StockBatch) -> StockBatch:
        row = mapper.new_row(batch)
        self.session.add(row)
        self.session.flush()
        self._replace_categories(row.id, batch.category_ids)
        self.session.flush()
        self.session.refresh(row)
        mapper.sync(batch, row)
        return batch

    def save(self, batch: StockBatch) -> None:
        # The row was loaded (and usually locked) earlier in this session, so this is an identity-map hit.
        row = self.session.get(Ingredient, batch.id)
        mapper.apply(row, batch)
        if batch.categories_dirty:
            self._replace_categories(row.id, batch.category_ids)
            batch.categories_dirty = False
        for event in batch.pull_events():
            self.session.execute(
                text("INSERT INTO ingredient_usage_logs(user_id,ingredient_id,cooking_id,before_status,after_status) "
                     "VALUES (:uid,:id,:cid,:old,:new)"),
                {"uid": event.owner_id, "id": event.batch_id, "cid": event.cooking_id,
                 "old": event.before, "new": event.after})
        self.session.flush()
        self.session.refresh(row)
        mapper.sync(batch, row)

    def _replace_categories(self, batch_id, ids):
        # The batch row is already locked by owner in this transaction, so the links are safe to rewrite.
        self.session.execute(delete(IngredientCategory).where(IngredientCategory.ingredient_id == batch_id))
        self.session.add_all([IngredientCategory(ingredient_id=batch_id, category_id=i) for i in ids])
