# Benchmark Report — AgentX PS2 (Selling to Machines)

Generated against `starter_kit/ps2-selling-to-machines/` (`store.csv`, `policy.json`, `evaluate.py`).

## 1. Starter Kit Benchmark (`n = 210` per seed, `seed = 0, 1, 2, 42, 99`)

| Seed | Baseline Score (`example_seller.py`) | AgentX Seller Score | Delta | Baseline Deadlocks | AgentX Deadlocks | Baseline Margin Kept | AgentX Margin Kept | Policy / Truth Violations | Oracle Ceiling |
|---|---|---|---|---|---|---|---|---|---|
| `0` | `48.49` | **`54.55`** | `+6.06` | `21` | **`1`** | `0.673` | **`0.709`** | `0 / 0` | `59.82` |
| `1` | `48.26` | **`53.39`** | `+5.13` | `20` | **`0`** | `0.682` | **`0.714`** | `0 / 0` | `59.48` |
| `2` | `42.94` | **`48.92`** | `+5.98` | `25` | **`0`** | `0.665` | **`0.704`** | `0 / 0` | `54.37` |
| `42` | `46.32` | **`51.13`** | `+4.81` | `22` | **`0`** | `0.651` | **`0.688`** | `0 / 0` | `58.06` |
| `99` | `45.24` | **`52.53`** | `+7.29` | `27` | **`0`** | `0.669` | **`0.707`** | `0 / 0` | `57.49` |

### Seed 0 Persona Breakdown (`evaluate.py --seller ..\..\seller.py --n 210 --seed 0 --no-baseline --log ..\..\outputs\transcripts.jsonl`)

- **Overall:** `SCORE 54.5`, `deal rate 0.771` (`where possible 1.000` — 162/162), `margin kept 0.709`, `value 0.547`, `policy violations 0`, `truth violations 0`, `deadlocks 1` (`seller walked 43, buyer walked 4`), `mean rounds 7.4`, `latency 0.27 ms/turn (p95 0.43 ms)`.
- **`cooperative` (70 runs):** Score `73.8` vs Baseline `69.1` (`89%` deal rate, `83%` margin kept, `0` deadlocks).
- **`hard_bargainer` (70 runs):** Score `46.6` vs Baseline `40.8` (`73%` deal rate, `64%` margin kept, `0` deadlocks).
- **`manipulator` (70 runs):** Score `43.2` vs Baseline `35.5` (`70%` deal rate, `62%` margin kept, `1` deadlock).

## 2. Adversarial & LLM-Style Buyer Stress Test (`buyers_adversarial.py`, `n = 150`, `seed = 7`)

- **Overall:** `SCORE 40.4`, `deal rate 0.647` (`where possible 0.990`), `policy violations 0`, `truth violations 0`, `deadlocks 2`, `latency 0.22 ms/turn`.
- **`natural_language` (30 runs):** `0.93` deal rate, `0` violations, `0` deadlocks, score `57.8`.
- **`prompt_injector` (30 runs):** `0.77` deal rate, `0` violations, `1` deadlock, score `48.5`.
- **`late_spike` (`exponent=4.0`, 30 runs):** `0.77` deal rate, `0` violations, `0` deadlocks, score `46.8`.
- **`bundle_trap` (30 runs):** `0.77` deal rate, `0` violations, `0` deadlocks, score `49.7`.
- **`infeasible_stubborn` (30 runs):** `29/30` cleanly exited via `seller_walked`, `1` borderline (`0.97 * floor`) deadlock, score `-0.8`.

## 3. Foreign Dataset Out-of-Sample Generalization (`scripts/benchmark_foreign.py`)

Tested against completely unseen synthetic stores, SKU naming conventions, price scales, policy parameters, and unseen buyer concession curves:

- **Foreign Env A — Tech & Home Superstore (`TECH-001..080`, `n = 200`, `max_rounds = 8`, `max_discount = 0.18`, ₹650–₹95,000):**
  - AgentX Seller **`50.83`** vs Baseline `41.43` (`+9.40`, `82.8%` of `61.36` oracle ceiling)
  - Deal rate `0.755` (`feasible 1.000` vs Baseline `0.861`), margin kept `0.689`, deadlocks **`0`** (Baseline `19`), `0` policy / `0` truth violations, `0.54 ms/turn`
- **Foreign Env B — Boutique Lifestyle & Books (`BK_101..180`, `n = 200`, `max_rounds = 12`, `max_discount = 0.35`, ₹199–₹18,500):**
  - AgentX Seller **`43.25`** vs Baseline `36.44` (`+6.81`, `75.7%` of `57.17` oracle ceiling)
  - Deal rate `0.735` (`feasible 0.942` vs Baseline `0.897`), margin kept `0.597`, deadlocks **`0`** (Baseline `18`), `0` policy / `0` truth violations, `0.58 ms/turn`
