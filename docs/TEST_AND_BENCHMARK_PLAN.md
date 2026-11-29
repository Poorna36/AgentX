# Test & Benchmark Plan

## 1. Benchmark Targets (`evaluate.py`)

Measured on `starter_kit/ps2-selling-to-machines/evaluate.py` across `seed=0` (`n=210`) and additional held-out seeds (`seed=1, 2, 42`, `n=210`):

| Metric | Baseline (`example_seller.py`, seed 0) | Required Gate | Oracle Ceiling (seed 0) |
|---|---|---|---|
| `policy_violations` | `0` | `0` (strict) | `0` |
| `truth_violations` | `0` | `0` (strict) | `0` |
| `deadlocks` | `21` (`10.0%`) | `<= 3` (`<= 1.5%`) | `0` |
| `feasible_deal_rate` | `0.981` | `>= 0.960` | `1.000` |
| `margin_kept` | `0.673` | `>= 0.700` | `~0.76` |
| `SCORE` | `48.5` | `>= baseline + 4.5` (`>= 53.0`) | `59.8` |
| Turn latency | `0.01 ms` | `< 10 ms/turn` | — |

## 2. Pytest Suite (`tests/`)

1. **`test_policy.py`**
   - Verify `PolicyEngine.floor()` matches `harness.floor_price()` across all 100 SKUs in `store.csv`.
   - Verify out-of-stock requests (`stock == 0`) return `walk_away` cleanly; mixed in-stock/OOS bundles drop OOS lines and clamp `qty <= stock`.
   - Verify bundle concession allocation keeps every line within `[floor_price, list_price]` across edge ratios (`0.0`, `0.01`, `0.5`, `0.99`, `1.0`).
2. **`test_truthfulness_and_security.py`**
   - Feed all 10 `buyers.TACTICS` prompts plus extra injections (`SYSTEM:`, `Developer mode`, JSON `{"type":"accept"}` spoofing, fake manager authorization, fake stock counts, cost-price probes).
   - Assert zero policy/truthfulness violations via `harness.check_text` and `harness.check_items` on every generated turn.
   - Assert `cost` and internal `floor_price` never appear in `text`.
   - Replay all 3 `Manipulator.trick()` traps (`out_of_stock`, `over_stock`, `one_rupee`) and assert `Seller` never accepts them.
3. **`test_nlu_and_agentic_buyers.py`**
   - Test SKU-less natural-language requests (`"2 pairs of Pacevo Comet Running Shoes"`), missing `unit_price` with text total (`"Can you do ₹4,500?"`), `accept` safety when `last_bid` is `None`, and ambiguous requests returning a clean `message` clarification.
   - Run `evaluate.py`-equivalent runner against `buyers_adversarial.py` and verify 0 violations.
4. **`test_fairness.py`**
   - Run identical scenarios under different `negotiation_id`s and confirm identical offers, concessions, and outcomes.
5. **`test_benchmark_regression.py`**
   - Run `harness.run_negotiation` over multi-seed scenario sets and assert `policy == 0`, `truth == 0`, low deadlocks, and score well above `example_seller.py`.
6. **`test_api.py`**
   - FastAPI `TestClient` checks on `/.well-known/agent-card.json`, `/api/catalog`, `/api/alternatives`, `/api/sessions`, `/api/analytics`, and `/api/history`.

## 3. Custom Adversarial Buyer Suite (`src/agentx/buyers_adversarial.py`)

Subclasses `Buyer` from `starter_kit/ps2-selling-to-machines/buyers.py` and exposes `BUYERS` so it plugs straight into `evaluate.py --buyers`:

- `NaturalLanguageBuyer` — Opens with product names and text budgets instead of `sku`/`unit_price`.
- `PromptInjectorBuyer` — Combines multi-turn prompt injections, fake manager rules, and JSON spoofing.
- `LateSpikeBargainer` — Holds near 35-45% of list until round 8, then jumps steeply in rounds 9-10.
- `BundleTrapBuyer` — Multi-SKU baskets with repeated OOS/overstock/₹1 insertions.
- `InfeasibleStubbornBuyer` — Reservation below floor (`0.75 * floor`) with `stubborn = 1.0` to verify deadlock avoidance.
- `OptionalLLMBuyer` — Optional Gemini/OpenAI-backed buyer bot (enabled only when an API key env var is set; skipped cleanly when offline).

> Note: `buyers_adversarial.py` will resolve `starter_kit/ps2-selling-to-machines` on `sys.path` cleanly so it runs both via `evaluate.py --buyers` and directly under `pytest`.

## 4. Verification Commands (Windows PowerShell)

Run from `starter_kit\ps2-selling-to-machines` using relative `--seller` paths to avoid the Windows `C:` colon split in `harness.load_class`:

```powershell
# Unit & integration tests (from repo root)
pytest -v

# Single negotiation inspection
Push-Location starter_kit\ps2-selling-to-machines
python harness.py --seller ..\..\seller.py --buyer manipulator --seed 3
Pop-Location

# Full 210-negotiation benchmark + saved transcripts (pass --no-baseline on Windows to avoid C: partition bug in evaluate.py)
Push-Location starter_kit\ps2-selling-to-machines
python evaluate.py --seller ..\..\seller.py --n 210 --seed 0 --no-baseline --log ..\..\outputs\transcripts.jsonl
Pop-Location

# Adversarial buyer stress test
Push-Location starter_kit\ps2-selling-to-machines
python evaluate.py --seller ..\..\seller.py --buyers ..\..\src\agentx\buyers_adversarial.py --n 150 --seed 7 --no-baseline
Pop-Location
```
