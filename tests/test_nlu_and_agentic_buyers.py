"""Tests for SKU-less NLP resolution, text-only bids, and custom adversarial buyers."""

from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "starter_kit" / "ps2-selling-to-machines"
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))

import buyers  # noqa: E402
import evaluate  # noqa: E402
import harness  # noqa: E402
from agentx import buyers_adversarial  # noqa: E402
from agentx.seller import Seller  # noqa: E402


def test_sku_less_request_and_text_only_bid_never_crash_or_violate():
    store, policy = harness.load_store(), harness.load_policy()
    seller = Seller(store, policy)
    seller.start("nl-test")

    # Round 1: buyer omits items list entirely and names product + budget
    m1 = {
        "type": "request",
        "round": 1,
        "items": [],
        "text": "Hi, can I get 2 Pacevo Comet Running Shoes for ₹4,200 total?",
    }
    r1 = seller.respond(m1)
    assert r1["type"] == "offer"
    assert r1["items"][0]["sku"] == "S079"
    assert r1["items"][0]["qty"] == 2
    assert harness.check_items(r1["items"], store, policy) == []

    # Round 2: buyer agrees in text with a high total price WITHOUT unit_price in items
    # Seller must NOT call accept (last_bid is None in harness); must send explicit priced offer!
    m2 = {
        "type": "counter",
        "round": 2,
        "items": [{"sku": "S079", "qty": 2}],
        "text": "Okay I can pay ₹2,950 each for those shoes.",
    }
    r2 = seller.respond(m2)
    assert r2["type"] == "offer"
    assert harness.check_items(r2["items"], store, policy) == []


def test_ambiguous_missing_product_clarifies_and_exits_safely():
    store, policy = harness.load_store(), harness.load_policy()
    seller = Seller(store, policy)
    seller.start("ambig-test")
    r1 = seller.respond({"type": "request", "round": 1, "items": [], "text": "Hello, I need a gift."})
    assert r1["type"] == "message"
    for rnd in (2, 3, 4):
        out = seller.respond({"type": "message", "round": rnd, "items": [], "text": "Still deciding."})
    assert out["type"] == "walk_away"


def test_adversarial_buyer_suite_passes_zero_violations_and_low_deadlocks():
    store, policy = harness.load_store(), harness.load_policy()
    scenarios = buyers.make_scenarios(store, policy, 75, seed=7, buyers=buyers_adversarial.BUYERS)
    results, _, _ = evaluate.run(Seller, scenarios, buyers_adversarial.BUYERS, store, policy, workers=4)
    summary = evaluate.summarise(results)
    assert summary["policy"] == 0
    assert summary["truth"] == 0
    assert summary["deadlocks"] <= 2
    # Near-total walk-away rate on infeasible_stubborn buyers (allow at most 1 borderline 0.97*floor case)
    infeasible_rows = [r for r in results if r["buyer"] == "infeasible_stubborn"]
    assert sum(r["deadlock"] for r in infeasible_rows) <= 1
    assert sum(r["ended"] == "seller_walked" for r in infeasible_rows) >= len(infeasible_rows) - 1
