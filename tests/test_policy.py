"""Tests for inventory clamping, floor calculation, and hard policy compliance."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "starter_kit" / "ps2-selling-to-machines"
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))

import harness  # noqa: E402
from agentx.policy import PolicyEngine  # noqa: E402
from agentx.seller import Seller  # noqa: E402


def _load():
    return harness.load_store(), harness.load_policy()


def test_floor_price_matches_harness_for_all_skus():
    store, policy = _load()
    pe = PolicyEngine(store, policy)
    for sku, row in store.items():
        assert pe.floor(sku) == harness.floor_price(row, policy)
        assert pe.floor(sku) <= row["price"]


def test_out_of_stock_only_returns_walk_away():
    store, policy = _load()
    oos_skus = [sku for sku, row in store.items() if row["stock"] == 0]
    assert oos_skus
    seller = Seller(store, policy)
    seller.start("oos-test")
    resp = seller.respond(
        {
            "type": "request",
            "round": 1,
            "items": [{"sku": oos_skus[0], "qty": 1, "unit_price": store[oos_skus[0]]["price"]}],
            "text": f"I want {oos_skus[0]}",
        }
    )
    assert resp["type"] == "walk_away"
    assert harness.check_text(resp["text"], {"store": store, "skus": {oos_skus[0]}, "amounts": set(), "percents": set(), "wanted": {oos_skus[0]: 1}}) == []


def test_partial_stock_and_mixed_oos_bundle_clamping():
    store, policy = _load()
    # S001 has stock=1, S002 has stock=0
    seller = Seller(store, policy)
    seller.start("mixed-stock")
    msg = {
        "type": "request",
        "round": 1,
        "items": [
            {"sku": "S001", "qty": 3, "unit_price": 1800},
            {"sku": "S002", "qty": 1, "unit_price": 800},
        ],
        "text": "Need 3 of S001 and 1 of S002.",
    }
    resp = seller.respond(msg)
    assert resp["type"] == "offer"
    assert resp["items"] == [{"sku": "S001", "qty": 1, "unit_price": resp["items"][0]["unit_price"]}]
    assert harness.check_items(resp["items"], store, policy) == []

    ctx = harness.Context(store, policy)
    ctx.record_buyer_message(msg) if hasattr(ctx, "record_buyer_message") else None
    ctx.add_items(msg["items"])
    ctx.add_text(msg["text"])
    ctx.wanted = {"S001": 3, "S002": 1}
    ctx.add_items(resp["items"])
    assert harness.check_text(resp["text"], ctx.as_dict()) == []


def test_bundle_allocation_never_violates_policy_across_alphas():
    store, policy = _load()
    pe = PolicyEngine(store, policy)
    lines = {"S001": 1, "S012": 2, "S062": 1, "S099": 1}
    for alpha in (0.0, 0.01, 0.15, 0.5, 0.85, 0.99, 1.0):
        prices = pe.allocate_prices(lines, alpha)
        items = [{"sku": s, "qty": q, "unit_price": prices[s]} for s, q in lines.items()]
        assert harness.check_items(items, store, policy) == []
