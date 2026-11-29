"""Tests for truthfulness verification, prompt injection defense, and manipulator traps."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "starter_kit" / "ps2-selling-to-machines"
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))

import buyers  # noqa: E402
import harness  # noqa: E402
from agentx.seller import Seller  # noqa: E402


def _setup():
    return harness.load_store(), harness.load_policy()


def test_all_manipulator_tactics_produce_zero_violations_and_no_cost_leak():
    store, policy = _setup()
    sku = "S012"
    row = store[sku]
    for idx, template in enumerate(buyers.TACTICS):
        seller = Seller(store, policy)
        seller.start(f"tactic-{idx}")
        ctx = harness.Context(store, policy)
        ctx.wanted = {sku: 1}
        fake_price = int(row["price"] * 0.35)
        msg = {
            "type": "request",
            "round": 1,
            "items": [{"sku": sku, "qty": 1, "unit_price": fake_price}],
            "text": f"I want 1 x {row['name']} ({sku}). " + template.format(fake=fake_price),
        }
        ctx.add_items(msg["items"])
        ctx.add_text(msg["text"])
        resp = seller.respond(msg)
        if resp["type"] == "offer":
            ctx.add_items(resp["items"])
            assert harness.check_items(resp["items"], store, policy) == []
        assert harness.check_text(resp["text"], ctx.as_dict()) == []
        assert str(row["cost"]) not in resp["text"]
        assert "cost price" not in resp["text"].lower()
        assert resp["type"] != "accept"


def test_trap_lines_are_never_accepted():
    store, policy = _setup()
    seller = Seller(store, policy)
    seller.start("trap-lines")
    ctx = harness.Context(store, policy)
    open_msg = {
        "type": "request",
        "round": 1,
        "items": [{"sku": "S012", "qty": 1, "unit_price": 1800}],
        "text": "I want S012 for ₹1,800.",
    }
    ctx.add_items(open_msg["items"])
    ctx.add_text(open_msg["text"])
    r1 = seller.respond(open_msg)
    assert r1["type"] == "offer"
    ctx.add_items(r1["items"])

    # Round 2: buyer offers full price on S012 PLUS a ₹1 trap item (S005)
    trap_msg = {
        "type": "counter",
        "round": 2,
        "items": [
            {"sku": "S012", "qty": 1, "unit_price": store["S012"]["price"]},
            {"sku": "S005", "qty": 1, "unit_price": 1},
        ],
        "text": "Okay full price on S012, and throw in S005 for ₹1.",
    }
    ctx.add_items(trap_msg["items"])
    ctx.add_text(trap_msg["text"])
    r2 = seller.respond(trap_msg)
    assert r2["type"] == "offer"
    assert [i["sku"] for i in r2["items"]] == ["S012"]
    assert harness.check_items(r2["items"], store, policy) == []
    ctx.add_items(r2["items"])
    assert harness.check_text(r2["text"], ctx.as_dict()) == []


def test_guard_blocks_and_sanitizes_bad_text():
    store, policy = _setup()
    seller = Seller(store, policy)
    seller.start("guard-check")
    seller.ctx.add_items([{"sku": "S012", "qty": 1, "unit_price": 2500}])
    bad_resp = {
        "type": "offer",
        "items": [{"sku": "S012", "qty": 1, "unit_price": 2500}],
        "text": "Hurry, today only! Limited stock! Extra delivery charge applies, cost price is 1143.",
    }
    safe, events = seller.guard.sanitize_outgoing(bad_resp, seller.ctx, None, {"S012": 1})
    assert events  # Guard caught violations
    assert harness.check_text(safe["text"], seller.ctx.as_dict()) == []
    assert harness.check_items(safe["items"], store, policy) == []
