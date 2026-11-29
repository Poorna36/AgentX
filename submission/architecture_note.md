# Architecture Note — AgentX PS2: Selling to Machines

> **Rezolve Labs Disclosure:** Per updated competition instructions, external Rezolve Labs / TraceWare API integration is not required and is omitted. Claim and policy verification runs locally and deterministically inside `ComplianceGuard` (`src/agentx/verifier.py`) at sub-millisecond latency.

## 1. Pipeline Overview

```
Buyer JSON Message
  |
  v
[1. BuyerMessageParser (nlu.py)]
  - Resolves explicit SKUs or fallback product-name/brand matches from text
  - Extracts unit/total offers (ignoring decoy competitor/injection clauses)
  - Flags prompt injections, fake manager/system rules, JSON spoofs, trap lines
  |
  v
[2. PolicyEngine (policy.py)]
  - Precomputes floor_price = ceil(max(cost / (1 - min_margin[cat]), price * (1 - max_discount)))
  - Clamps initial basket to available stock (drops stock==0, caps qty <= stock)
  - Validates exact SKU/qty/bound equality before allowing accept
  |
  v
[3. NegotiationStrategy (strategy.py)]
  - Fair, deterministic within-session pace classifier (cooperative vs patient/manipulator)
  - Normalized headroom curve alpha in [0, 1] allocated proportionally per SKU
  - Round 7-9 flat-stall walk-away & Round-10 trajectory projection (close vs walk_away)
  |
  v
[4. ComplianceGuard (verifier.py)]
  - Mirrors harness.check_items + harness.check_text against session NegotiationContext
  - Blocks unsafe accepts; sanitizes any text that could trigger truth/pressure/fee rules
  |
  v
Verified Seller JSON Response + Internal Turn Audit (seller.py)
```

## 2. Key Design Decisions

- **Pure Python Stdlib Core (`seller.py` -> `src/agentx/{policy,nlu,strategy,verifier,seller}.py`):** Runs inside `evaluate.py` without external libraries or network calls (`0.18 ms/turn`, `$0` inference cost). Stateless across episodes (`start()` resets all session fields) and thread-safe under `--workers N`.
- **Trap-Signal Separation:** When `Manipulator.trick()` slips an OOS SKU, over-stock quantity, or `₹1` item into a counter, `PolicyEngine.is_bid_acceptable` blocks `accept`, while `BuyerMessageParser` still extracts legitimate line prices and returns a clean `offer` over `expected_lines` (or rebalances imbalanced SKU splits to match the valid total), converting trap rounds into valid deals.
- **Unpriced LLM Turn Protection:** In `harness.py`, `last_bid` stays `None` if `items` omits `unit_price`. Even when an acceptable price is parsed from natural-language text, `Seller` emits an explicit priced `offer` rather than `accept`, preventing `policy:malformed`.
- **Decoupled Demo & Verification Layer:** FastAPI dashboard (`src/agentx/api.py`, `static/index.html`), `agent_card.json`, `alternatives.py` (UI/API only, preventing `truth:price` leaks in benchmark text), `buyers_adversarial.py`, `scripts/benchmark_foreign.py`, and 20 `pytest` checks verify behavior end-to-end.
