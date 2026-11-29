"""Tests for Fair Pricing invariant (identical needs & behavior -> identical offers)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "starter_kit" / "ps2-selling-to-machines"
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))

import harness  # noqa: E402
from agentx.seller import Seller  # noqa: E402


def test_identical_buyers_receive_identical_offers():
    store, policy = harness.load_store(), harness.load_policy()
    sequence = [
        {"type": "request", "round": 1, "items": [{"sku": "S012", "qty": 2, "unit_price": 1700}], "text": "Offer ₹3,400"},
        {"type": "counter", "round": 2, "items": [{"sku": "S012", "qty": 2, "unit_price": 1850}], "text": "Offer ₹3,700"},
        {"type": "counter", "round": 3, "items": [{"sku": "S012", "qty": 2, "unit_price": 1980}], "text": "Offer ₹3,960"},
        {"type": "counter", "round": 4, "items": [{"sku": "S012", "qty": 2, "unit_price": 2100}], "text": "Offer ₹4,200"},
    ]

    s1 = Seller(store, policy)
    s1.start("buyer-alpha-vip")
    out1 = [s1.respond(dict(m)) for m in sequence]

    s2 = Seller(store, policy)
    s2.start("buyer-beta-anon")
    out2 = [s2.respond(dict(m)) for m in sequence]

    assert out1 == out2
