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
    Scales cleanly to arbitrary policy.max_rounds.
    """

    _COOP_CURVE = (0.95, 0.87, 0.76, 0.62, 0.42, 0.14, 0.06, 0.02, 0.00, 0.00)
    _PATIENT_CURVE = (0.97, 0.93, 0.88, 0.82, 0.74, 0.65, 0.54, 0.42, 0.26, 0.00)
    _COOP_BARS = (0.88, 0.80, 0.68, 0.50, 0.05, 0.00, 0.00, 0.00, 0.00, 0.00)
    # Removed the round-9 bump (0.48 → 0.40) to prevent premature accepts on patient buyers
    _PATIENT_BARS = (0.90, 0.85, 0.80, 0.72, 0.64, 0.56, 0.48, 0.40, 0.40, 0.00)
    # Fast-conceder curve: compressed version of _COOP_CURVE that closes by round 4
    _FAST_CURVE = (0.90, 0.72, 0.42, 0.10, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00)
    _FAST_BARS  = (0.80, 0.60, 0.30, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00)

    def __init__(self, policy_engine: PolicyEngine):
        self.pe = policy_engine

    @staticmethod
    def _interp_schedule(schedule: tuple[float, ...], round_num: int, max_rounds: int) -> float:
        """Sample a schedule cleanly for any max_rounds >= 2 (exact at len(schedule))."""
        n = len(schedule)
        if max_rounds <= 1:
            return schedule[-1]
        if max_rounds == n:
            idx = max(0, min(n - 1, round_num - 1))
            return schedule[idx]
        if round_num >= max_rounds:
            return schedule[-1]
        pos = ((max(1, round_num) - 1) / (max_rounds - 1)) * (n - 1)
        lo = int(pos)
        hi = min(n - 1, lo + 1)
        frac = pos - lo
        return schedule[lo] * (1.0 - frac) + schedule[hi] * frac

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
        # Fast-conceder: buyer moved ≥0.15 headroom in first 2 rounds already
        if len(u_history) >= 2 and (u_history[-1] - u_history[0]) >= 0.15 and u_history[-1] >= 0.0:
            return "fast_conceder"
        if len(u_history) >= 3 and (u_history[-1] - u_history[0]) >= 0.15 and u_history[-1] >= -0.05:
            return "cooperative"
        return "hard_bargainer"

    def _curve_alpha(self, round_num: int, pace: str) -> float:
        if pace == "fast_conceder":
            fast_horizon = min(5, self.pe.max_rounds)
            return self._interp_schedule(self._FAST_CURVE[:fast_horizon], round_num, fast_horizon)
        if pace == "cooperative":
            coop_horizon = min(6, self.pe.max_rounds)
            if round_num <= 6:
                return self._interp_schedule(self._COOP_CURVE[:6], round_num, coop_horizon)
            return self._interp_schedule(self._COOP_CURVE, round_num, self.pe.max_rounds)
        return self._interp_schedule(self._PATIENT_CURVE, round_num, self.pe.max_rounds)

    def _accept_threshold(self, round_num: int, pace: str) -> float:
        if pace == "fast_conceder":
            fast_horizon = min(5, self.pe.max_rounds)
            return self._interp_schedule(self._FAST_BARS[:fast_horizon], round_num, fast_horizon)
        if pace == "cooperative":
            coop_horizon = min(6, self.pe.max_rounds)
            if round_num <= 6:
                return self._interp_schedule(self._COOP_BARS[:6], round_num, coop_horizon)
            return 0.0
        return self._interp_schedule(self._PATIENT_BARS, round_num, self.pe.max_rounds)

    def _final_round_projection(
        self,
        ratio_history: list[float],
        floor_ratio: float,
        pace: str = "standard",
    ) -> tuple[bool, float, str]:
        """On final round when bid < floor, decide between walking away vs safe projected offer."""
        r_open = ratio_history[0]
        r_now = ratio_history[-1]
        r_prev = ratio_history[-2] if len(ratio_history) >= 2 else r_open
        r_prev2 = ratio_history[-3] if len(ratio_history) >= 3 else r_prev

        delta_last = max(0.0, r_now - r_prev)
        delta_prev = max(0.0, r_prev - r_prev2)
        total_climb = max(0.0, r_now - r_open)

        # Flat over the last 3 turns while still below floor -> infeasible / stalled
        if len(ratio_history) >= 3 and (r_now - ratio_history[-3]) <= 0.003 and r_now < floor_ratio - 0.01:
            return True, floor_ratio, f"flat late trajectory ({r_now:.3f} vs floor {floor_ratio:.3f})"

        # Estimate step multiplier from observed curvature (accelerating vs linear/decelerating)
        accel_mult = 1.40 if delta_last > delta_prev + 1e-4 else 1.15
        aggressive_r = r_now + accel_mult * delta_last
        if aggressive_r < floor_ratio - 0.003:
            return (
                True,
                floor_ratio,
                f"projected max ratio {aggressive_r:.3f} below floor {floor_ratio:.3f}",
            )

        # When buyer's trend clearly overshoots floor (high-reservation), aim higher
        # Only for manipulator/hard_bargainer pace — cooperative buyers already concede enough
        if pace in ("manipulator", "hard_bargainer") and aggressive_r >= floor_ratio + 0.05:
            safe_step = max(0.90 * delta_last, 0.28 * total_climb)
        else:
            safe_step = max(0.75 * delta_last, 0.22 * total_climb)
        safe_target_r = max(floor_ratio, r_now + safe_step)
        return False, safe_target_r, f"safe final-round target {safe_target_r:.3f} (proj {aggressive_r:.3f})"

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
        stall_start = max(4, round(0.7 * self.pe.max_rounds))
        if stall_start <= round_num < self.pe.max_rounds and len(ratio_history) >= 4:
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
        max_rounds = self.pe.max_rounds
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
        early_cutoff = max(2, round(0.4 * max_rounds))
        late_cutoff = max(3, max_rounds - 1)
        if u_now is not None and round_num <= late_cutoff and u_now >= 0.0:
            cushion = 0.14 if round_num <= early_cutoff else (0.08 if round_num < late_cutoff else 0.10)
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

        # 1b. Opportunistic counter-above-bid for cooperative buyers with high opening bid
        # When buyer bid already yields u≥0.60 on round 1, try to stay above their current bid
        # instead of anchoring down from list price. This recovers margin when reservation >> list.
        if (
            pace == "cooperative"
            and round_num == 1
            and u_now is not None
            and u_now >= 0.60
            and last_bid_acceptable
        ):
            bump_alpha = min(0.96, u_now + 0.20)
            target_alpha = max(target_alpha, bump_alpha)

        # 2. Trap-contaminated counter whose legitimate lines are already acceptable
        trap_close_round = max(2, max_rounds - 2)
        if parsed.trap_flags and parsed.bid_unit_prices and u_now is not None and u_now >= 0.0:
            if u_now >= self._accept_threshold(round_num, pace) or round_num >= trap_close_round:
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

        # 3. Early stall walk-away
        early_walk, early_reason = self._early_stall_check(round_num, ratio_history, u_history, floor_ratio)
        if early_walk:
            return StrategyDecision(action="walk_away", rationale=f"walking away ({pace}): {early_reason}", pace=pace)

        # 3b. Pre-penultimate: if pace is manipulator/hard_bargainer and buyer conceded ≥0.10
        #     headroom in last 2 rounds, avoid jumping straight to floor — stay one step above.
        if pace in ("manipulator", "hard_bargainer") and len(u_history) >= 2:
            recent_climb = u_history[-1] - u_history[-2]
            if recent_climb >= 0.10 and u_now is not None and 0.0 <= u_now < 0.08:
                target_alpha = max(0.04, target_alpha)

        # 4. Final-round trajectory-aware close or walk-away
        if round_num >= max_rounds:
            if not ratio_history:
                return StrategyDecision(action="walk_away", rationale=f"no priced bid by round {max_rounds}", pace=pace)
            walk_away, safe_target_r, r_final_reason = self._final_round_projection(ratio_history, floor_ratio, pace)
            if walk_away:
                return StrategyDecision(
                    action="walk_away",
                    rationale=f"walking away ({pace}): {r_final_reason}",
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
