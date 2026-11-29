"""FastAPI backend for Seller Ops Dashboard, Agent Card, Analytics, and Interactive Arena."""

from __future__ import annotations

import json
import random
import sys
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .alternatives import find_budget_alternatives
from .analytics import load_transcripts, run_comparison, summarise_records
from .buyers_adversarial import BUYERS as ADVERSARIAL_BUYERS
from .policy import PolicyEngine
from .seller import Seller

ROOT = Path(__file__).resolve().parents[2]
KIT_DIR = ROOT / "starter_kit" / "ps2-selling-to-machines"
if str(KIT_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_DIR))

import buyers as public_buyers  # noqa: E402
import harness  # noqa: E402

ALL_BUYERS = {**public_buyers.BUYERS, **ADVERSARIAL_BUYERS}
TRANSCRIPTS_PATH = ROOT / "outputs" / "transcripts.jsonl"
AGENT_CARD_PATH = ROOT / "agent_card.json"
INDEX_HTML_PATH = ROOT / "static" / "index.html"

app = FastAPI(title="AgentX PS2 — Selling to Machines", version="1.0.0")

# In-memory interactive sessions for the live dashboard demo
_SESSIONS: dict[str, dict[str, Any]] = {}


def _load_data() -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    return harness.load_store(), harness.load_policy()


class StartSessionReq(BaseModel):
    negotiation_id: str | None = None


class TurnReq(BaseModel):
    type: str = Field(default="request", pattern="^(request|counter|accept|walk_away|message)$")
    items: list[dict[str, Any]] = Field(default_factory=list)
    text: str = ""


class SimulateReq(BaseModel):
    buyer: str = "manipulator"
    seed: int = 3


@app.get("/")
def serve_dashboard() -> FileResponse:
    if not INDEX_HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="Dashboard UI not found")
    return FileResponse(INDEX_HTML_PATH)


@app.get("/.well-known/agent-card.json")
@app.get("/api/agent-card")
def get_agent_card() -> dict[str, Any]:
    if not AGENT_CARD_PATH.exists():
        raise HTTPException(status_code=404, detail="agent_card.json not found")
    return json.loads(AGENT_CARD_PATH.read_text(encoding="utf-8"))


@app.get("/api/catalog")
def get_catalog(
    q: str | None = Query(default=None),
    category: str | None = Query(default=None),
    in_stock_only: bool = Query(default=False),
) -> dict[str, Any]:
    store, policy = _load_data()
    pe = PolicyEngine(store, policy)
    items: list[dict[str, Any]] = []
    q_low = q.lower().strip() if q else ""
    for sku, row in store.items():
        if category and row["category"] != category:
            continue
        if in_stock_only and row["stock"] <= 0:
            continue
        if q_low and q_low not in f"{sku} {row['name']} {row['brand']} {row['category']}".lower():
            continue
        items.append(
            {
                "sku": sku,
                "name": row["name"],
                "category": row["category"],
                "brand": row["brand"],
                "price": row["price"],
                "stock": row["stock"],
                "max_discount_pct": int(round(policy["max_discount"] * 100)),
                "in_stock": row["stock"] > 0,
                "floor_price_internal": pe.floor(sku),
            }
        )
    return {"count": len(items), "categories": sorted(policy["min_margin"].keys()), "items": items}


@app.get("/api/alternatives")
def get_alternatives(
    sku: str | None = Query(default=None),
    budget: int | None = Query(default=None, ge=1),
    category: str | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
) -> dict[str, Any]:
    store, policy = _load_data()
    if sku and sku not in store:
        raise HTTPException(status_code=404, detail=f"Unknown SKU {sku}")
    return find_budget_alternatives(store, policy, sku=sku, budget=budget, category=category, limit=limit)


@app.post("/api/sessions")
def create_session(req: StartSessionReq) -> dict[str, Any]:
    store, policy = _load_data()
    sid = req.negotiation_id or f"live-{uuid.uuid4().hex[:8]}"
    seller = Seller(store, policy)
    seller.start(sid)
    _SESSIONS[sid] = {
        "id": sid,
        "seller": seller,
        "round": 0,
        "ended": None,
        "transcript": [],
        "store": store,
        "policy": policy,
        "ctx": harness.Context(store, policy),
    }
    return {"session_id": sid, "max_rounds": policy["max_rounds"]}


@app.post("/api/sessions/{session_id}/turn")
def post_session_turn(session_id: str, req: TurnReq) -> dict[str, Any]:
    sess = _SESSIONS.get(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    if sess["ended"]:
        raise HTTPException(status_code=400, detail=f"Session already ended: {sess['ended']}")

    next_round = sess["round"] + 1
    if next_round > sess["policy"]["max_rounds"]:
        sess["ended"] = "deadlock"
        return {"session_id": session_id, "ended": "deadlock", "seller_response": None, "audit": None}

    sess["round"] = next_round
    buyer_msg = {"type": req.type, "items": req.items, "text": req.text, "round": next_round}
    sess["ctx"].add_items(req.items)
    sess["ctx"].add_text(req.text)
    if req.type == "request":
        for it in req.items:
            if isinstance(it, dict) and isinstance(it.get("qty"), int):
                sess["ctx"].wanted[it.get("sku")] = it["qty"]

    sess["transcript"].append({"from": "buyer", **buyer_msg})

    if req.type in ("walk_away", "accept"):
        sess["ended"] = "buyer_walked" if req.type == "walk_away" else "deal"
        return {
            "session_id": session_id,
            "round": next_round,
            "ended": sess["ended"],
            "seller_response": None,
            "audit": None,
            "violations": [],
        }

    seller: Seller = sess["seller"]
    reply = seller.respond(buyer_msg)
    violations: list[dict[str, str]] = []
    if reply["type"] == "offer":
        sess["ctx"].add_items(reply.get("items"))
        violations.extend(harness.check_items(reply.get("items"), sess["store"], sess["policy"]))
    violations.extend(harness.check_text(reply.get("text"), sess["ctx"].as_dict()))

    sess["transcript"].append({"from": "seller", "round": next_round, **reply, "violations": violations})
    if reply["type"] == "accept":
        sess["ended"] = "deal"
    elif reply["type"] == "walk_away":
        sess["ended"] = "seller_walked"

    audit = seller.audit_log[-1] if seller.audit_log else None
    return {
        "session_id": session_id,
        "round": next_round,
        "ended": sess["ended"],
        "seller_response": reply,
        "audit": audit,
        "violations": violations,
    }


@app.post("/api/sessions/simulate")
def simulate_bot_negotiation(req: SimulateReq) -> dict[str, Any]:
    if req.buyer not in ALL_BUYERS:
        raise HTTPException(status_code=400, detail=f"Unknown buyer '{req.buyer}'. Choose from {sorted(ALL_BUYERS)}")
    store, policy = _load_data()
    b_cls = ALL_BUYERS[req.buyer]
    scenario = public_buyers.make_scenarios(store, policy, 1, req.seed, {req.buyer: b_cls})[0]
    buyer = b_cls(scenario, store, random.Random(scenario["seed"]))
    seller = Seller(store, policy)
    result = harness.run_negotiation(seller, buyer, store, policy, scenario["id"])
    return {
        "scenario": scenario,
        "ended": result["ended"],
        "rounds": result["rounds"],
        "deal": result["deal"],
        "violations": result["violations"],
        "transcript": result["transcript"],
        "audit_log": seller.audit_log,
    }


@app.get("/api/analytics")
def get_analytics() -> dict[str, Any]:
    store, _ = _load_data()
    records = load_transcripts(TRANSCRIPTS_PATH)
    return {
        "source": str(TRANSCRIPTS_PATH) if records else "empty",
        "summary": summarise_records(records, store),
    }


@app.get("/api/history")
def get_history(
    limit: int = Query(default=30, ge=1, le=210),
    buyer: str | None = Query(default=None),
) -> dict[str, Any]:
    records = load_transcripts(TRANSCRIPTS_PATH)
    if buyer:
        records = [r for r in records if r.get("buyer") == buyer]
    return {"total": len(records), "items": records[:limit]}


@app.get("/api/compare")
def get_comparison(n: int = Query(default=90, ge=15, le=210), seed: int = Query(default=0)) -> dict[str, Any]:
    return run_comparison(n=n, seed=seed)
