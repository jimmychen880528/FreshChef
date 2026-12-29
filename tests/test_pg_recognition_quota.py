"""Real database check for the daily Gemini quota counters; isolated test DB only."""
import os
import secrets
from datetime import date

import pytest
from sqlalchemy import text

from backend.kernel.db import database_url, transaction
from backend.intake.infrastructure.quota import reserve

pytestmark = pytest.mark.skipif(os.getenv("FRESHCHEF_PG_TEST") != "1", reason="須明確啟用 PostgreSQL 獨立驗收")
DAY = date(2099, 1, 1)  # far-future day so real counters never collide


def make_user(session, tag):
    return session.scalar(text("INSERT INTO users (email, password_hash, display_name) "
                               "VALUES (:email, 'x', '額度驗收') RETURNING id"),
                          {"email": f"quota-{tag}@example.invalid"})


def test_member_and_global_daily_caps(monkeypatch):
    url = database_url()
    assert (url.host, url.port, url.database) == ("127.0.0.1", 5434, "freshchef_test")
    monkeypatch.setenv("M2_DAILY_USER_LIMIT", "3")
    monkeypatch.setenv("M2_DAILY_GLOBAL_LIMIT", "4")
    tags = [secrets.token_hex(6) for _ in range(2)]
    with transaction() as s:
        first, second = (make_user(s, t) for t in tags)
    try:
        results = []
        for _ in range(4):
            with transaction() as s:
                results.append(reserve(s, first, DAY))
        assert results == [True, True, True, False]
        with transaction() as s:
            assert reserve(s, second, DAY) is True   # site-wide total reaches 4
        with transaction() as s:
            assert reserve(s, second, DAY) is False  # global cap, member still under 3
        with transaction() as s:
            calls = dict(s.execute(text("SELECT user_id, calls FROM gemini_usage WHERE usage_date=:d"),
                                   {"d": DAY}).all())
        assert calls == {first: 3, second: 1}
    finally:
        with transaction() as s:
            s.execute(text("DELETE FROM gemini_usage WHERE usage_date=:d"), {"d": DAY})
            for t in tags:
                s.execute(text("DELETE FROM users WHERE email=:e"), {"e": f"quota-{t}@example.invalid"})
