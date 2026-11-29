# AgentX — Problem Statement 2: Selling to Machines Documentation

Documentation for our **Techfest IIT Bombay 2026–27 — AgentX: The Agentic Commerce Challenge (Challenge 2: Selling to Machines)** solution.

## Directory Contents

| Document | Purpose |
|---|---|
| [PRD_AND_FEATURE_SCOPE.md](./PRD_AND_FEATURE_SCOPE.md) | Reconciles the official Problem Statement 2 requirements with the project feature list. Explicitly defines In-Scope Core, In-Scope Stretch/Demo UI, and Skipped/Deferred features (including skipping Rezolve Labs integration). |
| [PROTOCOL_AND_BENCHMARK_SPEC.md](./PROTOCOL_AND_BENCHMARK_SPEC.md) | Exact technical specification derived from `starter_kit/ps2-selling-to-machines/`: `Seller` class contract, JSON message protocol, `store.csv` & `policy.json` math, `harness.py` policy & truthfulness checks, and `evaluate.py` scoring rules. |
| [ARCHITECTURE_AND_DESIGN.md](./ARCHITECTURE_AND_DESIGN.md) | Planned architecture for the pure-Python `Seller` negotiation engine, NLU buyer parser, manipulator defense, pre-emit compliance verifier, fairness & explainability modules, and lightweight FastAPI demo/dashboard layer. |
| [TEST_AND_BENCHMARK_PLAN.md](./TEST_AND_BENCHMARK_PLAN.md) | Strict testing, adversarial buyer simulation, benchmark gates, and validation workflow (`pytest`, `harness.py`, `evaluate.py`). |
| [SUBMISSION_CHECKLIST.md](./SUBMISSION_CHECKLIST.md) | Techfest Round 1 & Round 2 deliverables plan (abstract, architecture note, code + transcripts, 3-minute demo script, agent card). |

## Source References

- Official Problem Statement PDF: `../references/AgentX_3O6UMUkdocx_compressed_261129_222450.pdf`
- Project Feature List PDF: `../references/Features list_261129_222415.pdf`
- Official Starter Kit: `../starter_kit/ps2-selling-to-machines/`

## Key Constraints & Scope Decisions

1. **Target Challenge:** Problem Statement 2 — *Selling to Machines* (multi-round AI seller agent negotiating price and bundles profitably, within policy, and honestly against AI buyer bots).
2. **Rezolve Labs Integration Skipped:** Per updated competition guidance and project scope, Rezolve Labs / TraceWare API integration is intentionally omitted. All policy and truthfulness verification runs locally and deterministically with zero external API keys required for evaluation.
3. **Timeboxed Pragmatic Scope:** Heavy/external integrations (Rezolve Labs, Google Merchant Center OAuth catalog sync, full UCP checkout/post-purchase spec, multi-seller management portal, cross-user online RL) are skipped in favor of a rock-solid benchmarked `Seller` engine, adversarial testing suite, Agent Card, and a clean local FastAPI dashboard for demonstration.
4. **Strict Benchmark Readiness:** The core `Seller` class relies exclusively on the Python 3.9+ standard library so it runs safely inside any evaluation sandbox (`evaluate.py` / hidden LLM buyer harness) with sub-millisecond turn latency and guaranteed zero policy/truthfulness violations.
