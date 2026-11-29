"""Contract & functional tests for FastAPI routes, Agent Card, alternatives, and analytics."""

from __future__ import annotations

from agentx.api import (
    SimulateReq,
    StartSessionReq,
    TurnReq,
    app,
    create_session,
    get_agent_card,
    get_alternatives,
    get_analytics,
    get_catalog,
    get_comparison,
    get_history,
    post_session_turn,
    serve_dashboard,
    simulate_bot_negotiation,
)


def test_fastapi_routes_registered():
    paths = {route.path for route in app.routes}
    for expected in (
        "/",
        "/.well-known/agent-card.json",
        "/api/agent-card",
        "/api/catalog",
        "/api/alternatives",
        "/api/sessions",
        "/api/sessions/{session_id}/turn",
        "/api/sessions/simulate",
        "/api/analytics",
        "/api/history",
        "/api/compare",
    ):
        assert expected in paths


def test_dashboard_and_agent_card():
    resp = serve_dashboard()
    assert resp.path.exists()
    assert "AgentX PS2" in resp.path.read_text(encoding="utf-8")

    card = get_agent_card()
    assert card["negotiation_bounds"]["max_discount"] == 0.25
    assert card["protocol"]["max_rounds"] == 10


def test_catalog_and_budget_alternatives():
    cat = get_catalog(q=None, category="footwear", in_stock_only=True)
    assert cat["count"] > 0
    assert all(item["stock"] > 0 for item in cat["items"])

    alt = get_alternatives(sku="S096", budget=3500, category=None, limit=5)
    assert alt["reference"]["sku"] == "S096"
    assert len(alt["alternatives"]) > 0
    assert all(c["floor_price"] <= 3500 and c["stock"] > 0 for c in alt["alternatives"])


def test_live_session_and_bot_simulation():
    created = create_session(StartSessionReq(negotiation_id="api-test-1"))
    sid = created["session_id"]

    turn = post_session_turn(
        sid,
        TurnReq(
            type="request",
            items=[{"sku": "S012", "qty": 1, "unit_price": 1800}],
            text="Hi, can I get S012 for ₹1,800?",
        ),
    )
    assert turn["violations"] == []
    assert turn["seller_response"]["type"] == "offer"
    assert turn["audit"]["action"] == "offer"

    sim = simulate_bot_negotiation(SimulateReq(buyer="manipulator", seed=3))
    assert sim["violations"] == []
    assert sim["ended"] in ("deal", "seller_walked", "buyer_walked")


def test_analytics_history_and_comparison():
    ana = get_analytics()
    assert ana["summary"]["n"] == 210
    assert ana["summary"]["policy_violations"] == 0
    assert ana["summary"]["truth_violations"] == 0

    hist = get_history(limit=10, buyer=None)
    assert len(hist["items"]) == 10

    cmp_data = get_comparison(n=30, seed=0)
    assert cmp_data["agentx_seller"]["policy_violations"] == 0
    assert cmp_data["agentx_seller"]["truth_violations"] == 0
    assert cmp_data["score_delta"] > 0
