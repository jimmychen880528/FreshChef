"""Live price lookups: cache hits are free, real fetches are rate-limited, browser slots time out."""
from types import SimpleNamespace

import pytest

from backend.shopping import actions as shopping_actions
from backend.pricing.infrastructure import live_markets as shopping_live
from backend.kernel.ratelimit import Limiter
from backend.kernel.errors import APIError


@pytest.fixture(autouse=True)
def clean_cache():
    shopping_live._cache.clear()
    yield
    shopping_live._cache.clear()


@pytest.fixture
def fetches(monkeypatch):
    calls = []

    def fake_compare(name, **_kw):
        calls.append(name)
        return {"rows": [], "keyword": name, "n": len(calls)}

    monkeypatch.setattr(shopping_live, "compare", fake_compare)
    return calls


def test_cache_serves_repeats_and_normalises_key(fetches):
    first = shopping_live.compare_cached("雞蛋")
    again = shopping_live.compare_cached(" 雞 蛋 ")
    assert fetches == ["雞蛋"] and first == again


def test_cache_returns_independent_copies(fetches):
    shopping_live.compare_cached("雞蛋")["rows"].append("mutated")
    assert shopping_live.compare_cached("雞蛋")["rows"] == []


def test_before_fetch_runs_only_on_miss(fetches):
    seen = []
    shopping_live.compare_cached("牛奶", before_fetch=lambda: seen.append(1))
    shopping_live.compare_cached("牛奶", before_fetch=lambda: seen.append(2))
    assert seen == [1]


def test_before_fetch_can_block_the_fetch(fetches):
    def deny():
        raise APIError(429, "RATE_LIMITED", "x")

    with pytest.raises(APIError):
        shopping_live.compare_cached("豬肉", before_fetch=deny)
    assert fetches == []


def test_cache_expires(fetches, monkeypatch):
    shopping_live.compare_cached("蛋")
    stamp, value = shopping_live._cache["蛋"]
    shopping_live._cache["蛋"] = (stamp - shopping_live._CACHE_TTL - 1, value)
    shopping_live.compare_cached("蛋")
    assert fetches == ["蛋", "蛋"]


def test_cache_is_bounded(fetches, monkeypatch):
    monkeypatch.setattr(shopping_live, "_CACHE_MAX", 3)
    for i in range(6):
        shopping_live.compare_cached(f"item{i}")
    assert len(shopping_live._cache) == 3


def test_member_limit_counts_only_real_fetches(fetches):
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(limiter=Limiter())),
                              client=SimpleNamespace(host="203.0.113.9"))
    for _ in range(50):  # repeats of one keyword never touch the limiter
        shopping_actions.limited_compare(request, 7, "雞蛋")
    assert fetches == ["雞蛋"]
    for i in range(shopping_actions.LIVE_FETCHES_PER_MINUTE - 1):
        shopping_actions.limited_compare(request, 7, f"品項{i}")
    with pytest.raises(APIError) as exc:
        shopping_actions.limited_compare(request, 7, "一個新的")
    assert exc.value.status == 429
    # another member from another address is unaffected
    other = SimpleNamespace(app=request.app, client=SimpleNamespace(host="203.0.113.10"))
    shopping_actions.limited_compare(other, 8, "一個新的")


def test_browser_slot_timeout_skips_instead_of_hanging(monkeypatch):
    pytest.importorskip("playwright.sync_api")

    class Busy:
        def acquire(self, timeout=None):
            return False

        def release(self):
            raise AssertionError("a slot that was never acquired must not be released")

    monkeypatch.setattr(shopping_live, "_browser_slots", Busy())
    assert shopping_live.costco_cards("https://www.costco.com.tw/x", "雞蛋") == []
