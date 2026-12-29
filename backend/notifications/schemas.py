"""Notification request models."""
from ..kernel.schemas import StrictBody


class NotificationUpdate(StrictBody):
    read: bool
