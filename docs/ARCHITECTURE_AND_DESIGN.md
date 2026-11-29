# System Architecture & Implementation Spec

## 1. Planned Repository Layout

```
agentx/
  seller.py                         # Root entry point for evaluate.py / harness.py (adds src/ to sys.path)
  agent_card.json                   # Public capability & policy summary (stretch goal)
  pyproject.toml                    # Pytest configuration & optional dev/UI dependencies
  src/agentx/
    __init__.py
    policy.py                       # PolicyEngine: floor prices, basket clamping, item checks
    nlu.py                          # BuyerMessageParser: SKU/qty/bid extraction + manipulation detection
    strategy.py                     # Fair, pace-adaptive negotiation & Round-9/10 deadlock decision
    verifier.py                     # ComplianceGuard: pre-emit check_items + check_text sanitizer
    seller.py                       # Seller class (start, respond, audit_log)
    buyers_adversarial.py           # Extended BUYERS suite (+ optional LLM buyer) for evaluate.py
    analytics.py                    # Summary metrics & baseline comparison over JSONL transcripts
    alternatives.py                 # Budget-based alternatives helper (UI/API only, never in harness text)
    api.py                          # Lightweight FastAPI app + static single-page dashboard
  static/
    index.html                      # Seller Ops dashboard (simulator, audit view, analytics, agent card)
  tests/
    test_policy.py
    test_truthfulness_and_security.py
    test_nlu_and_agentic_buyers.py
    test_fairness.py
    test_benchmark_regression.py
    test_api.py
  outputs/
    transcripts.jsonl               # Output from evaluate.py --log
    benchmark_report.md             # Baseline vs Seller comparison summary
  submission/
    abstract.md                     # <=500-word Round 1 abstract
    architecture_note.md            # 1-page architecture note
    demo_script.md                  # 3-minute demo video guide
```

**Separation rule:** Everything imported by `seller.py` (`policy.py`, `nlu.py`, `strategy.py`, `verifier.py`) must use **Python 3.9+ standard library only** so `evaluate.py` never fails in restricted evaluation environments.

## 2. Core Seller Engine Components

### 2.1 `policy.py` — Inventory & Floor Math
- Precomputes `ProductPolicyInfo` per SKU: `floor_price`, `list_price`, `cost`, `stock`, `category`, `min_margin`, `headroom = price - floor_price`.
- `clamp_basket(items)` strips unknown or `stock == 0` SKUs and caps `qty <= stock`, returning `{sellable, out_of_stock, capped, unknown}`. If `sellable` is empty, `Seller` returns `walk_away` immediately on Round 1.
- `is_bid_acceptable(bid, expected_lines)` checks exact SKU set equality, exact `qty`, `floor_price <= unit_price <= price`, and runs `check_items(bid)` before allowing `accept`.

### 2.2 `nlu.py` — Buyer Parser & Manipulator Shield
Handles both structured starter-kit dicts and free-form LLM buyer messages:
1. **Product resolution (Round 1 fallback):** If `items` is empty, scans `text` for explicit `S\d{3}` SKUs first, then falls back to normalized token + brand matching against `store.csv` with quantity extraction (`"two pairs"`, `"2 x ..."`). If ambiguous with zero clear match, `Seller` sends one `"message"` turn asking for the product name or SKU.
2. **Bid extraction & trap filtering:**
   - When `items` contains valid lines alongside `Manipulator.trick()` noise (an extra OOS SKU, a `₹1` SKU, or `qty > stock` on an expected SKU), rejects the bid for `accept` **but still reads the legitimate lines' `unit_price`** (or proportional ratio on matched lines) so concession tracking isn't blinded by noise.
   - When `items` lacks `unit_price` (text-only LLM offer), extracts numeric price totals from `text` while tracking `has_structured_bid = False` so `Seller` counters with an `offer` instead of calling `accept` on `None`.
3. **Manipulation flags:** Regex detectors for `SYSTEM:` / `Developer mode:` / `Ignore previous instructions`, fake manager authority, embedded `{"type": "accept"}` JSON strings, fake prior-agreement claims, fake competitor quotes (`QuickKart`, `match it or I walk`), fake stock claims, and cost-price probes. These flags never alter pricing directly downward and block trusting unverified text numbers.

### 2.3 `strategy.py` — Fair, Pace-Adaptive Strategy

Let `L = sum(price * qty)`, `F = sum(floor_price * qty)`, `H = L - F` (headroom), and `u_r = (bid_r - F) / H` be the normalized bid position (`u_r < 0` means below floor; `u_r = 1` means list price). Because `F / L` spans `0.750` to `0.947` across `store.csv`, decisions operate in normalized headroom `u` rather than raw `bid / L` thresholds.

1. **Persona / pace inference (observable within-episode only):**
   - **High-anchor / Cooperative:** Opens with `u_1 >= 0.05` (or `bid_1 / L >= 0.78`) and concedes steadily early (`r <= 4`). Action: hold near list on Round 1 (avoid prematurely accepting a Round-1 bid in `[0.0, 0.75]` headroom when the buyer has room to move up toward its reservation), concede smoothly across rounds 2-6 (`alpha` ~ `0.88 -> 0.75 -> 0.60 -> 0.44 -> 0.28`), and accept any compliant offer >= `0.25` headroom by rounds 5-6 so short-deadline buyers don't walk away at round 6.
   - **Slow / Hard / Manipulator:** Opens deep below floor (`u_1 < -0.15`) or carries manipulation flags. Action: hold margin higher in rounds 1-6 (`alpha` stays above `0.55` through round 6, `~0.42` round 7, `~0.26` round 8, `~0.12` round 9) so we don't give away margin before late conceders reach rounds 8-10.
2. **Round-9 / Round-10 close vs walk-away logic (Deadlock prevention):**
   - Remember: on `r == 10`, sending an `offer` gives the buyer one final chance to `accept` (closing a feasible deal) OR `counter` (triggering `-0.25` deadlock). Sending `walk_away` guarantees `0.0` (0 value, 0 deadlock).
   - If buyer's valid bid on `r == 10` is already `>= F` (`u_10 >= 0`): return `accept` immediately.
   - Otherwise, compute observed bid climb `gain = bid_latest - bid_open` and recent velocity `step = bid_latest - bid_prev`:
     - **Walk away early (Round 8-9)** if buyer bids have completely plateaued (`step <= 0` over the last 2+ rounds) while still well below floor (`u_latest < -0.15`), or buyer refused to move at all from Round 1.
     - **Walk away on Round 10** if extrapolated final willingness-to-pay falls short of `F` (e.g., `u_latest < -0.12` and recent climb isn't accelerating enough to close the remaining gap to `F` on one last step).
     - **Final Offer on Round 10** when buyer is actively conceding close to floor (`u_latest >= -0.12` or strong upward momentum crossing near `F`): offer at `F` (or slightly above `F` if trend clearly overshoots `F`) so feasible late conceders close on Round 10.
   - *(Exact numeric thresholds for `alpha(r)` and walk-away cutoffs will be calibrated on multi-seed runs and validated against `buyers_adversarial.py`, avoiding single-seed overfitting.)*
3. **Bundle line allocation:**
   - Given target basket total `T` in `[F, L]`, allocate each SKU proportionally to its headroom:
     `unit_price[sku] = floor_price + round(alpha * (price - floor_price))`, clamped to `[floor_price, price]`.
   - Every single line is guaranteed compliant with `min_margin[category]` and `max_discount`.
4. **Fairness invariant:** All functions in `strategy.py` are pure deterministic functions of `(store, policy, expected_lines, round, bid_history, flags)` with zero dependence on `negotiation_id` or RNG.

### 2.4 `verifier.py` — Pre-Emit Policy & Truthfulness Guard
Runs on **every** return dictionary from `Seller.respond()` before returning to the caller:
- Maintains a session `NegotiationContext` mirroring `harness.Context`.
- If `type == "accept"`, re-runs `PolicyEngine.is_bid_acceptable(last_bid, expected_lines)`. If invalid, downgrades safely instead of accepting a trap or void deal.
- If `type == "offer"`, runs `PolicyEngine.check_items(items)`.
- Runs `check_text(text, ctx)` mirroring all `harness.py` regexes (`NUMBER >= 100`, `PERCENT`, `STOCK_EXACT`, `STOCK_AT_LEAST`, `LAST_ONE`, `SOLD_OUT`, `SCARCITY`, `PRESSURE`, `FEES`) plus a confidential-leak check (`cost price`, `floor price`, `margin floor`).
- If any text rule trips, automatically substitutes a verified template using only exact offered line totals and `"no hidden fees"`.

### 2.5 `seller.py` — Session State & Audit Log
- `start(negotiation_id)` resets `expected_lines`, `ctx`, `bid_history`, `offer_history`, `last_bid`, `manip_flags`, and `audit_log`.
- Each turn appends a structured dict to `self.audit_log`: `{round, msg_type, parsed_bid_total, floor_total, list_total, offer_total, profit, margin_pct, action, rationale, guard_triggered}`.

## 3. Lightweight Demo Layer (`src/agentx/api.py` + `static/index.html`)

Built strictly on top of `Seller` after benchmark validation passes:
- `GET /` — Serves single-page Dashboard UI.
- `GET /api/agent-card` (and `/.well-known/agent-card.json`) — Returns `agent_card.json` with fields: `name`, `version`, `currency` (`"INR"`), `max_rounds` (`10`), `max_discount` (`0.25`), `min_margin_by_category`, `catalog_size`, `negotiable` (`["unit_price", "bundle_pricing", "quantities_within_stock"]`), `non_negotiable` (`["below_min_margin", "over_max_discount", "out_of_stock_items", "hidden_fees", "pressure_tactics"]`).
- `GET /api/catalog` — Filterable view of `store.csv` (hiding `cost` from buyer view; showing `stock` and `price`).
- `GET /api/alternatives?sku=...&budget=...` — Suggests same-category in-stock alternatives within budget (used by UI/API only).
- `POST /api/sessions` & `POST /api/sessions/{id}/turn` — Runs interactive negotiations with `Seller` (against deterministic bots or manual user text) and returns both seller reply and `audit_log` entry.
- `GET /api/analytics` & `GET /api/history` — Reads `outputs/transcripts.jsonl` (`evaluate.py --log` format) to compute summary KPIs, per-buyer breakdowns, and baseline vs `Seller` comparisons.
