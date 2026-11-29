# AgentX PS2: Selling to Machines

Solution for **Techfest IIT Bombay 2026–27 — AgentX Problem Statement 2 (Selling to Machines)**.

A pure-Python stdlib `Seller` negotiation agent (`seller.py`) backed by a deterministic policy & truthfulness guard, manipulator defense, natural-language buyer parser, adversarial testing suite, and an optional FastAPI Seller Ops dashboard.

## Repository Layout

- [seller.py](./seller.py) — Entry point for `starter_kit/ps2-selling-to-machines/harness.py` and `evaluate.py`
- [agent_card.json](./agent_card.json) — Machine-readable Seller Agent Card (policy bounds & capabilities)
- `src/agentx/` — Core engine (`policy.py`, `nlu.py`, `strategy.py`, `verifier.py`, `seller.py`), adversarial buyers (`buyers_adversarial.py`), and demo web layer (`api.py`, `analytics.py`, `alternatives.py`)
- `tests/` — Automated `pytest` suite (policy, truthfulness/security, NLU/adversarial buyers, fairness, benchmark regression, FastAPI endpoints)
- `docs/` — Project documentation ([docs/README.md](./docs/README.md))
- `outputs/` — Saved `evaluate.py --log` transcripts and [benchmark_report.md](./outputs/benchmark_report.md)
- `submission/` — Round 1 deliverables (`abstract.md`, `architecture_note.md`, `demo_script.md`)

## Quick Start (Windows PowerShell)

```powershell
# 1. Run full test suite
pytest -v

# 2. Watch one negotiation against the Manipulator bot
Push-Location starter_kit\ps2-selling-to-machines
python harness.py --seller ..\..\seller.py --buyer manipulator --seed 3
Pop-Location

# 3. Run the 210-negotiation starter-kit benchmark (use relative path & --no-baseline on Windows)
Push-Location starter_kit\ps2-selling-to-machines
python evaluate.py --seller ..\..\seller.py --n 210 --seed 0 --no-baseline --log ..\..\outputs\transcripts.jsonl
Pop-Location

# 4. Run custom adversarial & LLM-style buyer stress test
Push-Location starter_kit\ps2-selling-to-machines
python evaluate.py --seller ..\..\seller.py --buyers ..\..\src\agentx\buyers_adversarial.py --n 150 --seed 7 --no-baseline
Pop-Location

# 5. Launch the local Seller Ops Dashboard (http://127.0.0.1:8000)
uvicorn agentx.api:app --app-dir src --port 8000
```
