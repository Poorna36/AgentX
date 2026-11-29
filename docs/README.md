# AgentX PS2: Selling to Machines

Project documentation for Techfest IIT Bombay 2026-27, Problem Statement 2 (*Selling to Machines*).

## Goal

Build a store seller agent that negotiates single items and multi-item bundles against automated buyer bots over a 10-round JSON protocol. The agent needs to maximize deal profit while keeping policy violations at 0, truthfulness violations at 0, and deadlocks near 0.

## Files in This Folder

- [PRD_AND_FEATURE_SCOPE.md](./PRD_AND_FEATURE_SCOPE.md) — Feature triage reconciling PS2 rules with `Features list_261129_222415.pdf` (what to build, what to keep UI-only, and what to skip).
- [PROTOCOL_AND_BENCHMARK_SPEC.md](./PROTOCOL_AND_BENCHMARK_SPEC.md) — Exact contracts from `starter_kit/ps2-selling-to-machines/`: `Seller` API, turn loop, `policy.json`, `store.csv` stats, `check_items`/`check_text` validation, scoring formula, and baseline numbers.
- [ARCHITECTURE_AND_DESIGN.md](./ARCHITECTURE_AND_DESIGN.md) — Planned directory layout, pure-stdlib `Seller` module breakdown, concession/walk-away strategy math, manipulator defense, and FastAPI demo/dashboard spec.
- [TEST_AND_BENCHMARK_PLAN.md](./TEST_AND_BENCHMARK_PLAN.md) — Acceptance thresholds, `pytest` test cases, custom adversarial buyers, and exact CLI commands for running `harness.py` and `evaluate.py`.
- [SUBMISSION_CHECKLIST.md](./SUBMISSION_CHECKLIST.md) — Techfest Round 1 / Round 2 deliverables, rubric weights, and build sequence before the Nov 30 deadline.

## Reference Inputs

- Official problem statement: `../references/AgentX_3O6UMUkdocx_compressed_261129_222450.pdf`
- Feature list PDF: `../references/Features list_261129_222415.pdf`
- Starter kit code & data: `../starter_kit/ps2-selling-to-machines/`

## Ground Rules & Constraints

1. **No Rezolve Labs / TraceWare dependency.** Per updated guidance, Rezolve Labs integration is not required and is omitted. Policy and truthfulness checks are enforced locally in Python.
2. **Keep the benchmarked `Seller` pure Python stdlib.** `evaluate.py` and the hidden leaderboard runner expect Python 3.9+ with no required third-party packages or live network calls inside `Seller.respond()`.
3. **Timeboxed scope.** Skip external integrations and over-engineered features (Google Merchant Center, full UCP checkout, multi-seller management UI, cross-user RL). Put engineering time into negotiation quality, LLM-buyer robustness, tests, and a clean local dashboard for the demo.
