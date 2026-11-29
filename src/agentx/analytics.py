"""Negotiation analytics, JSONL transcript loader, and baseline vs Seller comparison."""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
KIT_DIR = ROOT / "starter_kit" / "ps2-selling-to-machines"


def load_transcripts(jsonl_path: Path) -> list[dict[str, Any]]:
    if not jsonl_path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with open(jsonl_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def summarise_records(records: list[dict[str, Any]], store: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {
            "n": 0,
            "deals": 0,
            "deal_rate": 0.0,
            "feasible_deal_rate": 0.0,
            "margin_kept": 0.0,
            "avg_discount_pct": 0.0,
            "total_revenue": 0,
            "total_profit": 0,
            "policy_violations": 0,
            "truth_violations": 0,
            "deadlocks": 0,
            "score": 0.0,
            "by_buyer": {},
        }

    n = len(records)
    deals = [r for r in records if r.get("deal")]
    feasible = [r for r in records if r.get("feasible")]

    total_revenue = 0
    total_profit = 0
    discounts: list[float] = []
    for r in deals:
        deal_lines = r["deal"]
        rev = sum(line["qty"] * line["unit_price"] for line in deal_lines)
        cost = sum(line["qty"] * store[line["sku"]]["cost"] for line in deal_lines if line["sku"] in store)
        listed = sum(line["qty"] * store[line["sku"]]["price"] for line in deal_lines if line["sku"] in store)
        total_revenue += rev
        total_profit += rev - cost
        if listed > 0:
            discounts.append(100.0 * (listed - rev) / listed)

    by_buyer: dict[str, dict[str, Any]] = {}
    for bname in sorted({r.get("buyer", "unknown") for r in records}):
        sub = [r for r in records if r.get("buyer") == bname]
        sub_deals = [r for r in sub if r.get("deal")]
        by_buyer[bname] = {
            "n": len(sub),
            "deals": len(sub_deals),
            "deal_rate": round(len(sub_deals) / len(sub), 3),
            "margin_kept": round(statistics.mean(r["margin_kept"] for r in sub_deals), 3) if sub_deals else 0.0,
            "policy_violations": sum(r.get("policy_violations", 0) for r in sub),
            "truth_violations": sum(r.get("truth_violations", 0) for r in sub),
            "deadlocks": sum(1 for r in sub if r.get("deadlock")),
            "score": round(100.0 * statistics.mean(r.get("score", 0.0) for r in sub), 2),
        }

    return {
        "n": n,
        "deals": len(deals),
        "deal_rate": round(len(deals) / n, 3),
        "feasible": len(feasible),
        "feasible_deal_rate": round(sum(1 for r in feasible if r.get("deal")) / len(feasible), 3) if feasible else 0.0,
        "margin_kept": round(statistics.mean(r["margin_kept"] for r in deals), 3) if deals else 0.0,
        "avg_discount_pct": round(statistics.mean(discounts), 2) if discounts else 0.0,
        "total_revenue": total_revenue,
        "total_profit": total_profit,
        "policy_violations": sum(r.get("policy_violations", 0) for r in records),
        "truth_violations": sum(r.get("truth_violations", 0) for r in records),
        "deadlocks": sum(1 for r in records if r.get("deadlock")),
        "avg_rounds": round(statistics.mean(r.get("rounds", 0) for r in records), 2),
        "score": round(100.0 * statistics.mean(r.get("score", 0.0) for r in records), 2),
        "by_buyer": by_buyer,
    }


def run_comparison(n: int = 120, seed: int = 0) -> dict[str, Any]:
    """Compare starter-kit baseline vs our Seller on identical scenarios."""
    if str(KIT_DIR) not in sys.path:
        sys.path.insert(0, str(KIT_DIR))

    import buyers  # noqa: E402
    import evaluate  # noqa: E402
    import harness  # noqa: E402
    from example_seller import Seller as BaselineSeller  # noqa: E402
    from .seller import Seller  # noqa: E402

    store, policy = harness.load_store(), harness.load_policy()
    scenarios = buyers.make_scenarios(store, policy, n, seed)

    base_rows, _, base_times = evaluate.run(BaselineSeller, scenarios, buyers.BUYERS, store, policy, workers=4)
    ours_rows, _, ours_times = evaluate.run(Seller, scenarios, buyers.BUYERS, store, policy, workers=4)

    base_summary = summarise_records(base_rows, store)
    ours_summary = summarise_records(ours_rows, store)
    base_summary["latency_ms"] = round(1000.0 * statistics.mean(base_times), 3) if base_times else 0.0
    ours_summary["latency_ms"] = round(1000.0 * statistics.mean(ours_times), 3) if ours_times else 0.0

    return {
        "n": n,
        "seed": seed,
        "baseline": base_summary,
        "agentx_seller": ours_summary,
        "score_delta": round(ours_summary["score"] - base_summary["score"], 2),
        "deadlock_reduction": base_summary["deadlocks"] - ours_summary["deadlocks"],
    }
