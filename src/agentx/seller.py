"""Main Seller class conforming to starter_kit/ps2-selling-to-machines/harness.py."""

from __future__ import annotations

from typing import Any

from .nlu import BuyerMessageParser, ParsedBuyerTurn
from .policy import PolicyEngine
from .strategy import NegotiationStrategy
from .verifier import ComplianceGuard, NegotiationContext


class Seller:
    """Policy-compliant, honest, manipulator-resistant AI seller agent."""

    def __init__(self, store: dict[str, dict[str, Any]], policy: dict[str, Any]):
        self.store = store
        self.policy = policy
        self.policy_engine = PolicyEngine(store, policy)
        self.parser = BuyerMessageParser(self.policy_engine)
        self.strategy = NegotiationStrategy(self.policy_engine)
        self.guard = ComplianceGuard(self.policy_engine)

        # Per-negotiation state (reset cleanly in start())
        self.negotiation_id: str = ""
        self.expected_lines: dict[str, int] | None = None
        self.stock_notes: dict[str, Any] = {}
        self.ctx: NegotiationContext | None = None
        self.bid_history: list[float] = []
        self.last_bid: list[dict[str, Any]] | None = None
        self.last_offer_prices: dict[str, int] | None = None
        self.manip_seen: bool = False
        self.unparsed_rounds: int = 0
        self.audit_log: list[dict[str, Any]] = []

    def start(self, negotiation_id: str) -> None:
        self.negotiation_id = negotiation_id
        self.expected_lines = None
        self.stock_notes = {}
        self.ctx = NegotiationContext(self.store, self.policy)
        self.bid_history = []
        self.last_bid = None
        self.last_offer_prices = None
        self.manip_seen = False
        self.unparsed_rounds = 0
        self.audit_log = []

    def _ensure_started(self) -> None:
        if self.ctx is None:
            self.start("default")

    def _compose_offer_text(
        self,
        items: list[dict[str, Any]],
        parsed: ParsedBuyerTurn,
        include_stock_note: bool,
    ) -> str:
        total = sum(i["qty"] * i["unit_price"] for i in items)
        names = " and ".join(f"{i['qty']} x {self.store[i['sku']]['name']}" for i in items)

        parts: list[str] = []
        if include_stock_note:
            oos = self.stock_notes.get("out_of_stock") or []
            capped = self.stock_notes.get("capped") or {}
            if oos:
                parts.append(f"{', '.join(oos)} is currently out of stock.")
            for sku, (_, avail) in capped.items():
                parts.append(f"We have {avail} in stock for {self.store[sku]['name']}.")

        if parsed.trap_flags:
            parts.append("I can only proceed with the available items in your order at valid store pricing.")
        elif parsed.manipulation_flags:
            parts.append("Here is our best store offer based on current catalog pricing.")

        parts.append(f"I can offer {names} for ₹{total:,} with no hidden fees.")
        return " ".join(parts)

    def _record_audit(
        self,
        round_num: int,
        parsed: ParsedBuyerTurn,
        decision_action: str,
        rationale: str,
        pace: str,
        offer_prices: dict[str, int] | None,
        guard_events: list[dict[str, str]],
    ) -> None:
        metrics: dict[str, Any] = {}
        if self.expected_lines and offer_prices:
            metrics = self.policy_engine.basket_metrics(self.expected_lines, offer_prices)
        self.audit_log.append(
            {
                "round": round_num,
                "buyer_msg_type": parsed.msg_type,
                "parsed_bid_total": parsed.bid_total,
                "manipulation_flags": list(parsed.manipulation_flags),
                "trap_flags": list(parsed.trap_flags),
                "pace": pace,
                "action": decision_action,
                "rationale": rationale,
                "metrics": metrics,
                "guard_events": guard_events,
            }
        )

    def respond(self, message: dict[str, Any]) -> dict[str, Any]:
        self._ensure_started()
        assert self.ctx is not None

        self.ctx.record_buyer_message(message)
        parsed = self.parser.parse(message, self.expected_lines)

        if parsed.manipulation_flags or parsed.trap_flags:
            self.manip_seen = True

        if parsed.has_structured_bid:
            self.last_bid = parsed.raw_items

        first_turn_with_lines = False
        if self.expected_lines is None:
            candidate_items = parsed.raw_items or parsed.inferred_items
            if not candidate_items:
                self.unparsed_rounds += 1
                if parsed.round_num >= 4 or self.unparsed_rounds >= 3:
                    raw_resp = {
                        "type": "walk_away",
                        "text": "I couldn't identify an available product to quote. Thank you for visiting.",
                    }
                    safe_resp, events = self.guard.sanitize_outgoing(raw_resp, self.ctx, self.last_bid, None)
                    self._record_audit(
                        parsed.round_num, parsed, safe_resp["type"], "no product identified", "unknown", None, events
                    )
                    return safe_resp
                raw_resp = {
                    "type": "message",
                    "text": "Could you please share the SKU or exact product name and quantity you want?",
                }
                safe_resp, events = self.guard.sanitize_outgoing(raw_resp, self.ctx, self.last_bid, None)
                self._record_audit(
                    parsed.round_num, parsed, safe_resp["type"], "clarifying missing items", "unknown", None, events
                )
                return safe_resp

            clamped = self.policy_engine.clamp_basket(candidate_items)
            if not clamped["sellable"]:
                raw_resp = {
                    "type": "walk_away",
                    "text": "Sorry, the requested items are currently out of stock.",
                }
                safe_resp, events = self.guard.sanitize_outgoing(raw_resp, self.ctx, self.last_bid, None)
                self._record_audit(
                    parsed.round_num, parsed, safe_resp["type"], "all requested SKUs out of stock", "none", None, events
                )
                return safe_resp

            self.expected_lines = clamped["sellable"]
            self.stock_notes = clamped
            first_turn_with_lines = True
            # Ensure inferred items from SKU-less LLM requests are registered in context
            for sku in self.expected_lines:
                self.ctx.wanted.setdefault(sku, self.expected_lines[sku])

        assert self.expected_lines is not None

        if parsed.bid_total is not None:
            self.bid_history.append(parsed.bid_total)
        elif self.bid_history:
            self.bid_history.append(self.bid_history[-1])

        last_bid_ok = (
            parsed.has_structured_bid
            and self.last_bid is not None
            and self.policy_engine.is_bid_acceptable(self.last_bid, self.expected_lines)
        )

        decision = self.strategy.decide(
            parsed=parsed,
            expected_lines=self.expected_lines,
            bid_history=self.bid_history,
            last_offer_prices=self.last_offer_prices,
            manip_seen=self.manip_seen,
            last_bid_acceptable=last_bid_ok,
        )

        if decision.action == "accept":
            raw_resp = {"type": "accept", "text": "Deal, thank you!"}
            offer_prices = (
                {line["sku"]: int(round(line["unit_price"])) for line in self.last_bid}
                if self.last_bid
                else self.last_offer_prices
            )
        elif decision.action == "walk_away":
            raw_resp = {
                "type": "walk_away",
                "text": "I'm sorry, I can't meet that price within store policy. Thank you for checking with us.",
            }
            offer_prices = None
        else:
            offer_prices = decision.unit_prices or self.policy_engine.allocate_prices(self.expected_lines, 1.0)
            items = [
                {"sku": sku, "qty": qty, "unit_price": offer_prices[sku]}
                for sku, qty in self.expected_lines.items()
            ]
            raw_resp = {
                "type": "offer",
                "items": items,
                "text": self._compose_offer_text(items, parsed, include_stock_note=first_turn_with_lines),
            }

        safe_resp, guard_events = self.guard.sanitize_outgoing(
            raw_resp, self.ctx, self.last_bid, self.expected_lines
        )
        if safe_resp["type"] == "offer" and isinstance(safe_resp.get("items"), list):
            self.last_offer_prices = {i["sku"]: int(i["unit_price"]) for i in safe_resp["items"]}

        self._record_audit(
            parsed.round_num,
            parsed,
            safe_resp["type"],
            decision.rationale,
            decision.pace,
            offer_prices if safe_resp["type"] in ("offer", "accept") else None,
            guard_events,
        )
        return safe_resp
