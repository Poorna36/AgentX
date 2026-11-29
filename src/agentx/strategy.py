"""Fair, pace-adaptive negotiation strategy with deadlock avoidance (pure Python stdlib)."""

from __future__ import annotations

from dataclasses import dataclass

from .nlu import ParsedBuyerTurn
from .policy import PolicyEngine


@dataclass
class StrategyDecision:
    action: str  # "offer" | "accept" | "walk_away" | "message"
    alpha: float | None = None
    unit_prices: dict[str, int] | None = None
    rationale: str = ""
    pace: str = "standard"


class NegotiationStrategy:
    """Deterministic within-session pricing and walk-away policy.

    All decisions depend strictly on (policy_engine, expected_lines, round_num,
    observable bid history, manipulation/trap flags), preserving Fair Pricing
    across buyers with identical requests and behavior.
    """

    def __init__(self, policy_engine: PolicyEngine):
        self.pe = policy_engine

    def classify_pace(
        self,
        open_u: float | None,
        open_ratio: float | None,
        u_history: list[float],
        manip_seen: bool,
    ) -> str:
        if manip_seen:
            return "manipulator"
        if open_u is not None and open_ratio is not None:
            if open_u >= 0.05 or open_ratio >= 0.78:
                return "cooperative"
        if len(u_history) >= 3 and (u_history[-1] - u_history[0]) >= 0.15 and u_history[-1] >= -0.05:
            return "cooperative"
        return "hard_bargainer"

    @staticmethod
    def _curve_alpha(round_num: int, pace: str) -> float:
        if pace == "cooperative":
            schedule = {
                1: 0.95,
                2: 0.87,
                3: 0.76,
                4: 0.62,
                5: 0.42,
                6: 0.14,
                7: 0.06,
                8: 0.02,
                9: 0.00,
                10: 0.00,
            }
        else:
            schedule = {
                1: 0.97,
                2: 0.93,
                3: 0.88,
                4: 0.82,
                5: 0.74,
                6: 0.65,
                7: 0.54,
                8: 0.42,
                9: 0.26,
                10: 0.00,
            }
        return schedule.get(max(1, min(10, round_num)), 0.0)

    @staticmethod
    def _accept_threshold(round_num: int, pace: str) -> float:
        if pace == "cooperative":
            bars = {1: 0.88, 2: 0.80, 3: 0.68, 4: 0.50, 5: 0.05, 6: 0.00}
            return bars.get(round_num, 0.0)
        bars = {
            1: 0.90,
            2: 0.85,
            3: 0.80,
            4: 0.72,
            5: 0.64,
            6: 0.56,
            7: 0.48,
            8: 0.40,
            9: 0.48,
            10: 0.00,
        }
        return bars.get(round_num, 0.0)

    def _round10_projection(
        self,
        ratio_history: list[float],
        floor_ratio: float,
    ) -> tuple[bool, float, str]:
        """On Round 10 when bid < floor, decide between walking away vs safe projected offer."""
        r_open = ratio_history[0]
        r_now = ratio_history[-1]
        r_prev = ratio_history[-2] if len(ratio_history) >= 2 else r_open

        delta_last = max(0.0, r_now - r_prev)
        total_climb = max(0.0, r_now - r_open)

        # Flat over the last 3 turns while still below floor -> infeasible / stalled
        if len(ratio_history) >= 3 and (r_now - ratio_history[-3]) <= 0.003 and r_now < floor_ratio - 0.01:
            return True, floor_ratio, f"flat late trajectory ({r_now:.3f} vs floor {floor_ratio:.3f})"

        # Upper plausibility check: can buyer reach floor in one final step?
        aggressive_r = r_now + max(1.35 * delta_last, 0.32 * total_climb)
        if aggressive_r < floor_ratio - 0.010:
            return (
                True,
                floor_ratio,
                f"projected max ratio {aggressive_r:.3f} below floor {floor_ratio:.3f}",
            )

        # Conservative safe target above floor when momentum shows buyer has higher reservation
        safe_step = max(0.75 * delta_last, 0.22 * total_climb)
        safe_target_r = max(floor_ratio, r_now + safe_step)
        return False, safe_target_r, f"safe round-10 target {safe_target_r:.3f} (proj {aggressive_r:.3f})"

    def _early_stall_check(
        self,
        round_num: int,
        ratio_history: list[float],
        u_history: list[float],
        floor_ratio: float,
    ) -> tuple[bool, str]:
        if not ratio_history or not u_history:
            return False, ""
        u_now = u_history[-1]
        r_open = ratio_history[0]
        r_now = ratio_history[-1]
        if u_now >= -1e-6:
            return False, ""
        if 7 <= round_num <= 9 and len(ratio_history) >= 4:
            recent = ratio_history[-3:]
            if max(recent) - min(recent) <= 0.002 and (r_now - r_open) <= 0.005 and u_now < -0.15:
                return True, f"buyer stalled at ratio {r_now:.3f} below floor {floor_ratio:.3f}"
        return False, ""

    def decide(
        self,
        parsed: ParsedBuyerTurn,
        expected_lines: dict[str, int],
        bid_history: list[float],
        last_offer_prices: dict[str, int] | None,
        manip_seen: bool,
        last_bid_acceptable: bool,
    ) -> StrategyDecision:
        round_num = parsed.round_num
        list_total, floor_total, _, headroom = self.pe.basket_bounds(expected_lines)
        eff_headroom = max(1, headroom)
        floor_ratio = floor_total / list_total if list_total > 0 else 1.0

        ratio_history = [b / list_total for b in bid_history] if list_total > 0 else []
        u_history = [(b - floor_total) / eff_headroom for b in bid_history]

        open_u = u_history[0] if u_history else None
        open_ratio = ratio_history[0] if ratio_history else None
        pace = self.classify_pace(open_u, open_ratio, u_history, manip_seen)

        u_now = u_history[-1] if u_history else None
        target_alpha = self._curve_alpha(round_num, pace)

        # Keep offer above what buyer already showed willingness to pay (until final close)
        if u_now is not None and round_num <= 9 and u_now >= 0.0:
            cushion = 0.14 if round_num <= 4 else (0.08 if round_num <= 8 else 0.10)
            target_alpha = max(target_alpha, min(0.96, u_now + cushion))

        prev_alpha = 1.0
        if last_offer_prices is not None and eff_headroom > 0:
            prev_total = sum(last_offer_prices[s] * q for s, q in expected_lines.items())
            prev_alpha = max(0.0, min(1.0, (prev_total - floor_total) / eff_headroom))
            target_alpha = min(target_alpha, prev_alpha)

        # 1. Accept clean compliant structured bid when it clears round threshold or our target
        if last_bid_acceptable and u_now is not None:
            accept_bar = self._accept_threshold(round_num, pace)
            if u_now >= accept_bar or (round_num >= 2 and u_now >= target_alpha - 0.01):
                return StrategyDecision(
                    action="accept",
                    alpha=u_now,
                    rationale=f"bid u={u_now:.3f} clears round-{round_num} threshold {accept_bar:.3f} ({pace})",
                    pace=pace,
                )

        # 2. Trap-contaminated counter whose legitimate lines are already acceptable
        if parsed.trap_flags and parsed.bid_unit_prices and u_now is not None and u_now >= 0.0:
            if u_now >= self._accept_threshold(round_num, pace) or round_num >= 8:
                clean_prices = {
                    s: max(self.pe.floor(s), min(self.pe.info(s).price, parsed.bid_unit_prices[s]))
                    for s in expected_lines
                }
                return StrategyDecision(
                    action="offer",
                    alpha=u_now,
                    unit_prices=clean_prices,
                    rationale=f"clean counter matching valid lines while stripping traps {parsed.trap_flags}",
                    pace=pace,
                )

        # 3. Early stall walk-away (rounds 7-9)
        early_walk, early_reason = self._early_stall_check(round_num, ratio_history, u_history, floor_ratio)
        if early_walk:
            return StrategyDecision(action="walk_away", rationale=f"walking away ({pace}): {early_reason}", pace=pace)

        # 4. Round-10 trajectory-aware close or walk-away
        if round_num >= 10:
            if not ratio_history:
                return StrategyDecision(action="walk_away", rationale="no priced bid by round 10", pace=pace)
            walk_away, safe_target_r, r10_reason = self._round10_projection(ratio_history, floor_ratio)
            if walk_away:
                return StrategyDecision(
                    action="walk_away",
                    rationale=f"walking away ({pace}): {r10_reason}",
                    pace=pace,
                )
            if eff_headroom > 0 and list_total > 0 and floor_ratio < 1.0:
                safe_alpha = (safe_target_r - floor_ratio) / max(1e-6, 1.0 - floor_ratio)
                target_alpha = min(prev_alpha, max(0.0, min(1.0, safe_alpha)))
            else:
                target_alpha = 0.0

        # 5. Text-only LLM buyer offer that already meets threshold -> respond with explicit priced offer
        if (
            not parsed.has_structured_bid
            and parsed.bid_total is not None
            and u_now is not None
            and u_now >= self._accept_threshold(round_num, pace)
        ):
            offer_prices = self.pe.allocate_prices(expected_lines, min(1.0, max(0.0, u_now)))
            return StrategyDecision(
                action="offer",
                alpha=u_now,
                unit_prices=offer_prices,
                rationale=f"text-only bid u={u_now:.3f} converted to priced offer",
                pace=pace,
            )

        offer_prices = self.pe.allocate_prices(expected_lines, target_alpha)
        if last_offer_prices is not None:
            for sku in expected_lines:
                offer_prices[sku] = max(self.pe.floor(sku), min(offer_prices[sku], last_offer_prices[sku]))

        return StrategyDecision(
            action="offer",
            alpha=target_alpha,
            unit_prices=offer_prices,
            rationale=f"round-{round_num} {pace} offer at alpha={target_alpha:.3f}",
            pace=pace,
        )
