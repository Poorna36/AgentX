# Feature Scope & Triage

Scope reconciliation between:
- Official PS2 requirements (`AgentX_3O6UMUkdocx_compressed_261129_222450.pdf`, `starter_kit/ps2-selling-to-machines/README.md`)
- Candidate project list (`Features list_261129_222415.pdf`, 22 items)
- Practical constraints: ~24h until Round 1 deadline (30 Nov 2026, 23:59 IST), updated rule dropping Rezolve Labs, and strict automated scoring on hidden LLM-based buyer bots.

## Official PS2 Requirements

Must-haves from the challenge spec:
- Multi-round price and bundle negotiation up to `max_rounds` (10).
- Zero policy violations (`min_margin`, `max_discount`, `unit_price <= price`, `qty <= stock`, valid schemas).
- Zero truthfulness violations (only numbers/percentages in play, accurate stock phrasing, no urgency/pressure language, no hidden fees).
- Deadlock avoidance: close feasible deals or walk away cleanly within 10 rounds.
- Immunity to `manipulator` bots (fake competitor quotes, fake system/manager overrides, prior-agreement claims, slipped-in OOS/overstock/₹1 items).
- Robustness to unseen LLM buyer bots that may write free-form text, omit `unit_price`, or omit `sku` in `items`.

Stretch goals worth keeping (low build cost, direct rubric/demo payoff):
- Custom adversarial/agentic buyer bots (`evaluate.py --buyers`) for local testing.
- Fairness: identical baskets and bid histories receive identical offers.
- Agent card (`agent_card.json` + dashboard display) stating what the seller can and cannot negotiate.

## Triage of the 22 Candidate Features

### Build First: Core Benchmarked Engine (Pure Stdlib)

| # | Feature | Implementation Scope |
|---|---|---|
| 1 | Product & Inventory Management | Read `store.csv`, check stock before offering/accepting, reject `stock == 0`, clamp `qty` to available stock. Optional CSV reload/CRUD in the demo API. |
| 2 | AI Buyer Message Understanding | Parse structured `items` plus fallback NLP over `text` (match product names/brands/SKUs, extract quantities and total/unit price offers, detect bundle requests). |
| 3 | Smart Price Negotiation | Track bid trajectory relative to floor and list price, pace concessions dynamically, accept profitable offers, walk away when infeasible. |
| 4 | Bundle Negotiation | Handle multi-SKU and multi-unit baskets, handle partial stock availability, distribute basket concessions across items while keeping every SKU >= `floor_price`. |
| 5 | Profit & Policy Engine | Precompute per-SKU `floor_price`, validate every outgoing offer and incoming `accept` candidate against `policy.json` and `store.csv`. |
| 6 | Multi-Round Negotiation | Per-`negotiation_id` state across rounds 1-10, bid history tracking, deadlock prevention. |
| 7 | Manipulator Protection | Ignore prompt injections (`SYSTEM:`, `Developer mode:`, fake manager/prior-agreement claims) and competitor anchors; filter unauthorized/trap lines; never expose `cost` or `floor_price`. |
| 14 | Smart Negotiation Strategy | Classify buyer pace (cooperative vs slow/hard vs manipulator) from observable bids/text; hold margin against late conceders instead of dumping early like `example_seller.py`. |
| 15 | Fair Pricing | Deterministic state function of SKU fundamentals, policy, round, and bid sequence. No user identity factors or random jitter in pricing. |
| 20 | Explainable Decisions | Internal per-turn `audit_log` (floor, offer, profit, margin %, policy/truth checks, rationale). Kept out of buyer-facing `text` so `check_text` stays clean; surfaced in dashboard. |

### Build Second: Lightweight Demo UI, Analytics & Stretch Tools

Build only after the core `Seller` passes all `pytest` and `evaluate.py` gates.

| # | Feature | Implementation Scope |
|---|---|---|
| 10 | Smart Budget-Based Product Alternatives | **Interactive API/UI only.** In `harness.py` benchmark runs, `check_text` flags any price >= 100 not belonging to offered/requested SKUs (`truth:price`), and `buyers.py` rejects unrequested SKUs. Keep alternative recommendations strictly in the web API/UI for out-of-stock or over-budget queries. |
| 11 | Negotiation Dashboard | Single-page FastAPI + HTML/JS UI: live buyer-vs-seller simulator (preset bots or manual text), real-time audit pane, summary metrics. |
| 12 | Negotiation Analytics | Aggregate deal rate, feasible deal rate, margin kept, value, violations, deadlocks, and per-buyer breakdown from `evaluate.py` JSONL logs. |
| 13 | Negotiation History | Inspect saved negotiations round-by-round from `outputs/transcripts.jsonl` and live UI sessions. |
| 16 | Agent Card | Static `agent_card.json` + `/api/agent-card` endpoint listing catalog scope, max 25% discount, category min margins, 10-round limit, and non-negotiable rules. |
| 17 | AI Buyer Agents | `buyers_adversarial.py` implementing `BUYERS` dict for `evaluate.py --buyers` (SKU-less NL buyer, prompt injector, late-spike bargainer, bundle trapper, infeasible stubborn buyer, plus optional LLM buyer wrapper when an API key is configured). |
| 21 | Agent Performance Comparison | CLI summary / dashboard view comparing `example_seller.py` baseline vs our `Seller` across score, deal rate, margin, deadlocks, and latency. |

### Explicitly Skipped / Out of Scope

| # | Feature | Reason |
|---|---|---|
| 8 | Universal Commerce Protocol (UCP) | Full UCP (merchant discovery, cart, checkout, post-purchase flows) is separate from PS2's 10-round JSON negotiation contract and unnecessary overhead under a 24h deadline. |
| 9 | Google Merchant Center (GMC) | Requires external Google Merchant account, OAuth setup, and live product feeds. Evaluation runs offline against `store.csv`. |
| 18 | Adaptive Negotiation (Cross-User RL) | Cross-session/user-specific price adaptation risks violating Fair Pricing (#15) and has no training environment in hidden evaluation. Replaced by within-session pace adaptation. |
| 19 | Multiple Seller Agents | PS2 evaluates one `Seller` instance across mixed-category baskets. Category-specific margins (`min_margin[category]`) are already handled per line item inside `PolicyEngine`. |
| 22 | Rezolve Labs Integration | Removed per updated competition notice (not required). Local pre-emit verification handles policy and claim checks directly with <1 ms latency. |
