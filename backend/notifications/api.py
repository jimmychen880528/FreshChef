"""Public surface of the notifications context for other contexts (read only)."""
from datetime import timedelta
from sqlalchemy import select
from ..inventory import api as inventory
from .models import Notification
from .rules import notification_message, notification_type


def current(session, owner_id, today, days=3):
    """What the notification page would show now, soonest first: [{"ingredient_id","message","read"}].

    GET /notifications stores new reminders while listing; this one only computes them, so nothing is written."""
    batches = inventory.expiring_batches(session, owner_id, today + timedelta(days=days))
    seen = {(i, kind, expiry) for i, kind, expiry in session.execute(
        select(Notification.ingredient_id, Notification.type, Notification.expiry_date)
        .where(Notification.user_id == owner_id, Notification.read.is_(True)))}
    result = []
    for batch in sorted(batches, key=lambda b: (b.expiry_date, b.id)):
        kind = notification_type(batch.stock_status, batch.deleted_at, batch.expiry_date, today, days)
        if kind:
            result.append({"ingredient_id": batch.id, "message": notification_message(batch.name, kind, batch.expiry_date),
                           "read": (batch.id, kind, batch.expiry_date) in seen})
    return result
