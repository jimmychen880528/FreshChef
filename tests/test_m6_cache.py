import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.pricing.infrastructure import price_cache as prices
from backend.main import create_app


@pytest.mark.parametrize("enabled,path,expected", [("1", "/cache", 1), ("1", "", 0), ("0", "/cache", 0)])
def test_market_startup(monkeypatch, enabled, path, expected):
    calls = []
    monkeypatch.setenv("M6_WARM_CACHE", enabled)
    monkeypatch.setenv("M6_MARKET_CACHE", path)
    monkeypatch.setattr(prices, "live_prices", lambda: calls.append(True))
    with TestClient(create_app()):
        assert len(calls) == expected


def test_market_failed_update_keeps_only_valid_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(prices, "PRODUCTS", ["醬油"])
    monkeypatch.setenv("M6_SKIP_BROWSER_REFRESH", "0")
    calls = []

    def empty(name, *, render_costco=True):
        calls.append((name, render_costco))
        assert prices.refreshing()
        prices.refresh(tmp_path, [name])
        return {"rows": []}

    monkeypatch.setattr(prices.shopping_live, "compare", empty)
    target = tmp_path / "醬油.json"
    product = dict(price=47, product_title="醬油 780ml", url="https://example.com")
    for hours in (2, 25):
        observed = datetime.now(timezone.utc) - timedelta(hours=hours)
        target.write_text(json.dumps(dict(observed_at=observed.isoformat(),
                              rows=[dict(store="愛買", products=[product])])), encoding="utf8")
        prices.refresh(tmp_path, ["醬油"])
        offers, stale = prices.read_cache(tmp_path)
        assert "醬油" in stale
        assert [o["price"] for o in offers if o["store"] == "愛買"] == ([47] if hours == 2 else [])
    assert calls == [("醬油", True)] * 2
    assert not prices.refreshing()
