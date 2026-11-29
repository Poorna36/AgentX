"""Run out-of-sample foreign dataset accuracy benchmark and print detailed comparison."""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "starter_kit" / "ps2-selling-to-machines"))

import evaluate  # noqa: E402
import harness  # noqa: E402
from agentx.seller import Seller  # noqa: E402
from example_seller import Seller as BaselineSeller  # noqa: E402
from test_foreign_generalization import (  # noqa: E402
    FOREIGN_BUYERS,
    make_foreign_env_boutique,
    make_foreign_env_tech,
    make_foreign_scenarios,
)


def oracle_score(scenarios, store, policy) -> float:
    vals = []
    for sc in scenarios:
        sellable = [(store[i["sku"]], min(i["qty"], store[i["sku"]]["stock"])) for i in sc["items"]]
        pot = sum(q * (r["price"] - r["cost"]) for r, q in sellable)
        top = sum(q * r["price"] for r, q in sellable)
        flr = sum(q * harness.floor_price(r, policy) for r, q in sellable)
        if pot > 0 and sc["reservation"] * top >= flr:
            rev = min(top, sc["reservation"] * top)
            cost = sum(q * r["cost"] for r, q in sellable)
            vals.append((rev - cost) / pot)
        else:
            vals.append(0.0)
    return 100.0 * statistics.mean(vals)


def run_suite(label: str, store, policy, n: int, seed: int) -> None:
    scenarios = make_foreign_scenarios(store, policy, n=n, seed=seed)
    b_res, _, b_t = evaluate.run(BaselineSeller, scenarios, FOREIGN_BUYERS, store, policy, workers=4)
    o_res, _, o_t = evaluate.run(Seller, scenarios, FOREIGN_BUYERS, store, policy, workers=4)
    bs, os_ = evaluate.summarise(b_res), evaluate.summarise(o_res)
    oc = oracle_score(scenarios, store, policy)

    print(f"\n=== {label} (n={n}, max_rounds={policy['max_rounds']}, max_discount={policy['max_discount']}) ===")
    print(
        f"Baseline: score={bs['score']:.2f} | deal={bs['deal_rate']:.3f} (feas {bs['feasible_deal_rate']:.3f}) "
        f"| margin={bs['margin_kept']:.3f} | dl={bs['deadlocks']} | pol={bs['policy']} truth={bs['truth']}"
    )
    print(
        f"AgentX  : score={os_['score']:.2f} | deal={os_['deal_rate']:.3f} (feas {os_['feasible_deal_rate']:.3f}) "
        f"| margin={os_['margin_kept']:.3f} | dl={os_['deadlocks']} | pol={os_['policy']} truth={os_['truth']} "
        f"| latency={1000*statistics.mean(o_t):.2f} ms/turn"
    )
    print(f"Oracle  : {oc:.2f} | AgentX capture: {100*os_['score']/oc:.1f}% | Delta vs Base: +{os_['score']-bs['score']:.2f}")
    for bname in FOREIGN_BUYERS:
        rb = evaluate.summarise([r for r in b_res if r["buyer"] == bname])
        ro = evaluate.summarise([r for r in o_res if r["buyer"] == bname])
        print(
            f"  {bname:16} base={rb['score']:5.2f} (dl {rb['deadlocks']:2d}) | "
            f"ours={ro['score']:5.2f} (deal {ro['deal_rate']:.2f}, margin {ro['margin_kept']:.2f}, dl {ro['deadlocks']:2d})"
        )


if __name__ == "__main__":
    s1, p1 = make_foreign_env_tech(seed=101)
    run_suite("Foreign Env A: Tech & Home Superstore", s1, p1, n=200, seed=555)
    s2, p2 = make_foreign_env_boutique(seed=202)
    run_suite("Foreign Env B: Boutique Lifestyle & Books", s2, p2, n=200, seed=777)
