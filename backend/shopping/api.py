"""Public surface of the shopping context for other contexts."""
from .router import merge_pending, shopping_list  # noqa: F401
from .schemas import ConfirmedItems  # noqa: F401


def pending_count(session, owner_id):
    """Shopping items the member has not yet ticked off."""
    from sqlalchemy import func, select
    from .models import ShoppingItem
    return session.scalar(select(func.count()).select_from(ShoppingItem).where(
        ShoppingItem.user_id == owner_id, ShoppingItem.checked.is_(False)))
