"""Opt-in cloud settings; never allow arbitrary browser origins."""
import os
from urllib.parse import urlsplit


def pages_origin():
    value = os.getenv('FRESHCHEF_PAGES_ORIGIN', '').strip()
    if not value:
        return None
    p = urlsplit(value)
    if p.scheme != 'https' or not p.hostname or p.netloc != p.hostname or p.path or p.query or p.fragment:
        raise ValueError('FRESHCHEF_PAGES_ORIGIN must be an exact HTTPS origin without a path')
    return value
