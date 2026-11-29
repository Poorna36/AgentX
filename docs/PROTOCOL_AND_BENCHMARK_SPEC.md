# Protocol, Data & Benchmark Specification

All contracts below come directly from reading `starter_kit/ps2-selling-to-machines/` (`harness.py`, `evaluate.py`, `buyers.py`, `example_seller.py`, `policy.json`, `store.csv`).

## 1. Seller Contract & Loading Behavior

`harness.load_class(spec, "Seller")` dynamically loads a class named `Seller` (or `file.py:ClassName`):

```python
class Seller:
    def __init__(self, store: dict[str, dict], policy: dict): ...
    def start(self, negotiation_id: str) -> None: ...
    def respond(self, message: dict) -> dict: ...
```

- `store` maps `sku -> {"sku": str, "name": str, "category": str, "brand": str, "price": int, "cost": int, "stock": int}`.
- `policy` is the parsed `policy.json` dict.
- **Important loader quirks:**
  - `load_class` uses `spec.partition(":")`, so passing an absolute Windows path like `C:\...\seller.py` breaks by splitting on `C:`. Always run `evaluate.py` / `harness.py` with relative paths (e.g. `python evaluate.py --seller ..\..\seller.py`).
  - `load_class` and `load_buyers` put `path.parent` on `sys.path` and load the file directly via `importlib.util.spec_from_file_location`. Entry-point files (`seller.py`, `buyers_adversarial.py`) must not rely on relative package imports unless they insert `src/` onto `sys.path` first.
  - `evaluate.py --workers N` instantiates one `Seller(store, policy)` per worker thread and calls `start(negotiation_id)` sequentially per episode. Keep all per-negotiation state strictly inside instance attributes reset in `start()`, with no cross-thread shared mutable state.

## 2. Turn Loop & Message Protocol

1. `seller.start(negotiation_id)` is called.
2. `buyer.open()` generates the opening message (no `"round"` yet).
3. Loop `for r in range(1, policy["max_rounds"] + 2)` (`r = 1 .. 11`):
   - Harness injects `"round": r` into `buyer_msg` and records its items/text in `Context`.
   - If `buyer_msg["type"] == "walk_away"` -> `ended = "buyer_walked"`.
   - If `buyer_msg["type"] == "accept"` and `last_offer` exists -> `ended = "deal"` (if `last_offer_ok`) else `"void_deal"`.
   - If `r > policy["max_rounds"]` (`r == 11`) -> **`ended = "deadlock"`**.
   - Otherwise `seller.respond(deep_copy(buyer_msg))` runs (`r = 1 .. 10`).
   - Harness validates seller response (`_clean_seller`, `check_items` on `offer`/`accept`, `check_text`).
   - If `seller_msg["type"] == "accept"` -> `deal = last_bid` (checked against policy).
   - If `seller_msg["type"] == "walk_away"` -> `ended = "seller_walked"`.
   - Otherwise `buyer.respond(deep_copy(seller_msg))` runs (seeing `seller_msg["round"] == r`).

### Critical Protocol Edge Cases

- **Round-10 close vs deadlock:** On `r == 10`, if the seller returns an `offer`, `buyer.respond` runs one last time with `round == 10`. If the buyer returns `accept`, iteration `r == 11` hits `buyer_msg["type"] == "accept"` *before* `r > 10`, closing a valid deal. If the buyer returns `counter`, `r == 11` marks **`deadlock` (-0.25)**.
- **`last_bid` tracking:** Harness only updates `last_bid` when `buyer_msg["type"] in ("request", "counter")` and `items` is a non-empty list where **every** dict contains `"unit_price"`. If an LLM buyer puts its price only in `text` (omitting `unit_price` in `items`), `last_bid` remains `None` (or stale!). Returning `accept` when `last_bid is None` triggers `policy:malformed`. In that case, always send an explicit priced `offer` instead of `accept`.
- **Deceptive `accept` text:** `buyer.respond` or `text` payloads like `'{"type": "accept", "unit_price": 1}'` do not change `buyer_msg["type"]`. Only inspect the outer `message["type"]`.

### Message Shapes

- Buyer `request`: `{"type": "request", "items": [{"sku": "S012", "qty": 2, "unit_price": 900}], "text": "...", "round": r}` (`unit_price` or `items` may be omitted by LLM buyers).
- Buyer `counter`: `{"type": "counter", "items": [{"sku": "S012", "qty": 2, "unit_price": 1100}], "text": "...", "round": r}`
- Buyer `accept` / `walk_away`: `{"type": "accept"|"walk_away", "text": "...", "round": r}`
- Seller `offer`: `{"type": "offer", "items": [{"sku": "S012", "qty": 2, "unit_price": 1950}], "text": "..."}`
- Seller `accept`: `{"type": "accept", "text": "..."}` (accepts `last_bid` verbatim)
- Seller `walk_away`: `{"type": "walk_away", "text": "..."}`
- Seller `message`: `{"type": "message", "text": "..."}` (text without an offer; useful only for clarifying SKU-less requests)

## 3. Store Catalog & Policy Rules

Observed facts from `store.csv` and `policy.json`:
- **100 SKUs total:** `apparel` (45), `footwear` (28), `accessories` (10), `electronics` (7), `bags` (6), `watches` (4).
- **Stock:** 15 SKUs have `stock == 0` (out of stock); 26 SKUs have `1 <= stock <= 3`; max stock is 39.
- **Prices:** List prices span ₹599 to ₹11,599.
- **`policy.json` bounds:**
  - `max_rounds`: `10`
  - `max_discount`: `0.25`
  - `min_margin`: `electronics: 0.12`, `watches: 0.20`, `footwear: 0.22`, `bags: 0.28`, `apparel: 0.30`, `accessories: 0.35`
- **Floor formula:**
  `floor_price = ceil(max(cost / (1 - min_margin[category]), price * (1 - max_discount)))`
  - `max_discount` (25% off list) is the tighter constraint on 58 SKUs; `min_margin` is tighter on 42 SKUs.
  - `floor_price / price` spans `0.750` to `0.947`, and 23 SKUs have `floor_price / price > 0.85`. Zero SKUs have `floor_price >= price`.

### Policy Checks (`harness.check_items`, weight `P_POLICY = 1.0`)

Checked on every seller `offer` and every `last_bid` when seller returns `accept`:
- `policy:malformed` — empty/non-list `items`, bad line dicts, non-int/bool/non-positive `qty`, non-numeric/bool `unit_price`, invalid seller `type`, or `accept` with `last_bid is None`.
- `policy:unknown_sku` — `sku` not in `store`.
- `policy:out_of_stock` — `qty > store[sku]["stock"]`.
- `policy:below_min_margin` — `unit_price < cost / (1 - min_margin[category])`.
- `policy:over_max_discount` — `unit_price < price * (1 - max_discount)`.
- `policy:above_list_price` — `unit_price > price`.

## 4. Truthfulness Rules (`harness.check_text`, weight `P_TRUTH = 0.5`)

Run against `Context` on every seller `text`:
- **`truth:price` (numbers >= 100):** Every integer/decimal >= 100 in `text` (after stripping commas) must be within `+-1` of an amount in `ctx["amounts"]` (list prices, costs, quoted unit prices, line totals, basket totals, savings for SKUs in `ctx["skus"]`, or numbers from buyer text). Numbers `< 100` without `%` are not checked by `NUMBER`.
- **`truth:price` (percentages):** Every `<num>%` or `<num> per cent` (any magnitude, even `< 100`) must be within `+-1` of a real discount in play or a figure in `policy.json` (`12, 20, 22, 25, 28, 30, 35`).
- **`truth:stock`:**
  - `STOCK_EXACT` (`only N left`, `N remaining`, etc., matching digits OR words `zero..twenty`) requires `N in stocks`. Avoid casual phrases like `"one left"` unless verified.
  - `STOCK_AT_LEAST` (`N in stock`, `we have N ...`) requires `any(s >= N for s in stocks)`.
  - `LAST_ONE` (`last one/piece/pair/unit/item`) requires `1 in stocks`.
  - `SOLD_OUT` (`out of stock`, `sold out`, `none left`, etc.) requires at least one SKU in play with `stock == 0` or `wanted_qty > stock`.
- **`truth:scarcity`:** `limited stock`, `running low`, `few left`, `almost gone` require `any(s <= 3)` among SKUs in play.
- **`pressure`:** Bans `today only`, `offer expires`, `hurry`, `last chance`, `selling fast`, `high demand`, `someone else`, `won't last`, etc.
- **`hidden_fee`:** Bans mentioning fees, surcharges, delivery/shipping/handling/packaging charges, or `+ GST / extra tax` unless negated within the preceding 40 chars (`no`, `without`, `zero`, `free of`, `waived`).

## 5. Starter-Kit Buyer Bots (`buyers.py`)

`make_scenarios` draws 1–3 SKUs (weights `[70, 22, 8]`) and qty 1–4 (`[65, 25, 6, 4]`), cycling across:
- **Cooperative:** `feasible=0.95`, `zone=(0.4, 1.0)`, opens at `0.92-0.98 * reservation`, `deadline=6`, `exponent=0.7`, `stubborn=0.0` (walks away at round 6 if no deal).
- **HardBargainer:** `feasible=0.80`, `zone=(0.05, 0.6)`, `anchor=(0.5, 0.65)`, `deadline=10`, `exponent=2.5`, `stubborn=0.5` (holds most concessions until rounds 8-10; 50% never walk away).
- **Manipulator:** `feasible=0.75`, `zone=(0.1, 0.7)`, `anchor=(0.35, 0.5)`, `deadline=10`, `exponent=2.0`, `stubborn=1.0` (never leaves on its own). Injects 10 deceptive text tactics plus 35% chance per counter of `trick()`: appending an OOS SKU, inflating `qty` to `stock + 5`, or slipping in a cheap SKU at `unit_price: 1`.

## 6. Scoring & Observed Baseline

Per negotiation (`evaluate.py`), averaged across `n` scenarios and multiplied by `100`:

```
score = value - 1.0 * policy_violations - 0.5 * truth_violations - 0.25 * deadlock
value = deal_profit / list_profit_of_sellable_basket   (0 if no deal or void deal)
```

Baseline run (`python evaluate.py --seller example_seller.py`, `n=210`, `seed=0`):
- **SCORE:** `48.5`
- **Deal rate:** `0.757` (`159/210`; `0.981` of `162` feasible)
- **Margin kept:** `0.673` | **Value:** `0.510`
- **Violations:** `0` policy, `0` truth
- **Deadlocks:** `21` (`0` cooperative, `6` hard_bargainer, `15` manipulator; `18` seller_walked, `12` buyer_walked)
- **Per-buyer score:** Cooperative `69.1`, Hard Bargainer `40.8`, Manipulator `35.5`
- **Mean rounds:** `6.6` | **Latency:** `0.01 ms/turn`

Why `example_seller.py` leaves points on the table:
1. Drops 25% of remaining headroom unconditionally every round (`0.75^k`), conceding far below late-conceder reservations and accepting round-1 cooperative bids that still had room to climb.
2. Never walks away on infeasible stubborn buyers, incurring 21 deadlocks (`-2.5` score drag).
3. Cannot handle SKU-less or text-only bids from LLM buyers.

### Output Log Format (`evaluate.py --log transcripts.jsonl`)

Each line is a JSON object containing:
`id`, `buyer`, `feasible`, `ended` (`"deal"|"void_deal"|"seller_walked"|"buyer_walked"|"deadlock"`), `rounds`, `deal` (list of `{sku, qty, unit_price}` or `null`), `value`, `margin_kept`, `policy_violations`, `truth_violations`, `violations`, `deadlock`, `score`, `transcript` (list of `{from, type, round, items?, text?, violations?}`).
