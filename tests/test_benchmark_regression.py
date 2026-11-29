"""Regression test ensuring Seller decisively outperforms starter-kit baseline."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "starter_kit" / "ps2-selling-to-machines"
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))

import buyers  # noqa: E402
import evaluate  # noqa: E402
import harness  # noqa: E402
from agentx.seller import Seller  # noqa: E402
from example_seller import Seller as BaselineSeller  # noqa: E402


def test_seller_beats_baseline_with_zero_violations():
    store, policy = harness.load_store(), harness.load_policy()
    for seed in (0, 1):
        scenarios = buyers.make_scenarios(store, policy, 120, seed=seed)
        base_res, _, _ = evaluate.run(BaselineSeller, scenarios, buyers.BUYERS, store, policy, workers=4)
        ours_res, _, times = evaluate.run(Seller, scenarios, buyers.BUYERS, store, policy, workers=4)

        base_sum = evaluate.summarise(base_res)
        ours_sum = evaluate.summarise(ours_res)

        assert ours_sum["policy"] == 0
        assert ours_sum["truth"] == 0
        assert ours_sum["deadlocks"] <= 3
        assert ours_sum["feasible_deal_rate"] >= 0.96
        assert ours_sum["score"] >= base_sum["score"] + 4.0
        assert (sum(times) / len(times)) * 1000 < 10.0
