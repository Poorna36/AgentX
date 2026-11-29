# 3-Minute Demo Video Script

**0:00 – 0:35 | Problem & Baseline Failure**
- Show `starter_kit/ps2-selling-to-machines/evaluate.py` baseline (`example_seller.py`): `48.5` score, `21` deadlocks, exponential margin giveaway, no natural-language support.

**0:35 – 1:25 | Live Manipulator Defense (`harness.py` / Dashboard Arena)**
- Open FastAPI Dashboard (`uvicorn agentx.api:app --app-dir src`) -> **Live Negotiation Arena**.
- Run `manipulator` (seed `3`) and `bundle_trap`: point out prompt injections (`SYSTEM:`, `Developer mode:`, `{"type":"accept"}`), slipped ₹1/OOS items, how `Seller` strips traps while keeping valid price signal, and clean Round-10 walk-away (`0` violations).
- Highlight the right-hand **Explainable Decision Audit** panel (floor, offer, margin %, triggered shields) and show **Agent Card** tab (`/.well-known/agent-card.json`).

**1:25 – 2:20 | Benchmark Comparison & Adversarial Stress Suite**
- Show **Overview & Comparison** tab (or CLI `evaluate.py` output):
  - `54.5` vs `48.5` on seed `0` (`100%` feasible deal rate, `0.709` margin kept, `1` deadlock vs `21`, `0` violations).
  - Multi-seed consistency across seeds `0, 1, 2, 42, 99` (`52.55` avg vs `46.25` baseline; `1` total deadlock across 1,050 runs) and foreign stores (`+10.4` pts, `0` deadlocks).
  - Custom adversarial suite (`natural_language`, `prompt_injector`, `late_spike`, `bundle_trap`, `infeasible_stubborn`): `40.5` score, `0` violations, `0.18 ms/turn`.

**2:20 – 3:00 | Architecture & Production Feasibility**
- Walk briefly through `docs/ARCHITECTURE_AND_DESIGN.md` (5-stage pure-stdlib pipeline, Fairness test, pre-emit `ComplianceGuard`, `$0` API cost, `<1 ms/turn` latency) and show `pytest -v` passing all tests.
