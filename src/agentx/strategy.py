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
    _PATIENT_CURVE = (0.97, 0.93, 0.88, 0.82, 0.74, 0.65, 0.55, 0.43, 0.26, 0.00)
    _COOP_BARS = (0.88, 0.80, 0.68, 0.50, 0.05, 0.00, 0.00, 0.00, 0.00, 0.00)
    _PATIENT_BARS = (0.90, 0.85, 0.80, 0.72, 0.64, 0.56, 0.48, 0.40, 0.40, 0.00)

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
        # Promote to cooperative only if meaningful concession arrives within the early/mid horizon;
        # prevents late-round Boulware buyers crossing floor right before deadline from losing patience guard.
        if len(u_history) >= 3:
            early_window = max(4, round(0.72 * self.pe.max_rounds))
            idx = min(early_window - 1, len(u_history) - 1)
            if (u_history[idx] - u_history[0]) >= 0.15 and u_history[idx] >= -0.05:
                return "cooperative"
        return "hard_bargainer"

    def _curve_alpha(self, round_num: int, pace: str) -> float:
        if pace == "cooperative":
            coop_horizon = min(6, self.pe.max_rounds)
            if round_num <= 6:
                return self._interp_schedule(self._COOP_CURVE[:6], round_num, coop_horizon)
            return self._interp_schedule(self._COOP_CURVE, round_num, self.pe.max_rounds)
        return self._interp_schedule(self._PATIENT_CURVE, round_num, self.pe.max_rounds)

    def _accept_threshold(self, round_num: int, pace: str) -> float:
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

        # Conservative safe target above floor when momentum shows buyer has higher reservation;
        # strictly accelerating trajectories justify a slightly higher step without risking overshoot.
        step_coef = 0.88 if (delta_prev > 0.005 and delta_last >= 1.20 * delta_prev) else 0.75
        safe_step = max(step_coef * delta_last, 0.22 * total_climb)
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

        # 1. Unified close check: accept compliant bid or emit exact rebalanced clean counter
        accept_bar = self._accept_threshold(round_num, pace)
        wants_to_close = (
            u_now is not None
            and u_now >= 0.0
            and (u_now >= accept_bar or (round_num >= 2 and u_now >= target_alpha - 0.01))
        )
        if wants_to_close:
            if last_bid_acceptable:
                return StrategyDecision(
                    action="accept",
                    alpha=u_now,
                    rationale=f"bid u={u_now:.3f} clears round-{round_num} threshold {accept_bar:.3f} ({pace})",
                    pace=pace,
                )
            if parsed.bid_total is not None:
                # Try matching buyer's exact unit prices if every expected SKU is compliant (trap-only issue)
                if parsed.bid_unit_prices and all(
                    self.pe.floor(s) <= parsed.bid_unit_prices.get(s, -1) <= self.pe.info(s).price
                    for s in expected_lines
                ):
                    clean_prices = {s: int(parsed.bid_unit_prices[s]) for s in expected_lines}
                else:
                    # Rebalance across valid SKUs at u_now so total <= bid_total and every SKU in [floor, list]
                    clean_prices = self.pe.allocate_prices(expected_lines, min(1.0, max(0.0, u_now)))
                    target_cap = int(parsed.bid_total)
                    if last_offer_prices is not None:
                        for sku in expected_lines:
                            clean_prices[sku] = max(self.pe.floor(sku), min(clean_prices[sku], last_offer_prices[sku]))
                    total_now = sum(clean_prices[s] * q for s, q in expected_lines.items())
                    # Trim rounding excess (at most a few rupees) without breaking SKU floor
                    if total_now > target_cap:
                        excess = total_now - target_cap
                        for s in sorted(expected_lines, key=lambda k: clean_prices[k] - self.pe.floor(k), reverse=True):
                            q = expected_lines[s]
                            avail = (clean_prices[s] - self.pe.floor(s)) * q
                            if avail >= q and excess >= q:
                                drop = min(avail // q, excess // q)
                                clean_prices[s] -= drop
                                excess -= drop * q
                return StrategyDecision(
                    action="offer",
                    alpha=u_now,
                    unit_prices=clean_prices,
                    rationale=f"rebalanced clean counter at u={u_now:.3f} matching valid total (traps={parsed.trap_flags})",
                    pace=pace,
                )

        # 3. Early stall walk-away
        early_walk, early_reason = self._early_stall_check(round_num, ratio_history, u_history, floor_ratio)
        if early_walk:
            return StrategyDecision(action="walk_away", rationale=f"walking away ({pace}): {early_reason}", pace=pace)

        # 4. Final-round trajectory-aware close or walk-away
        if round_num >= max_rounds:
            if not ratio_history:
                return StrategyDecision(action="walk_away", rationale=f"no priced bid by round {max_rounds}", pace=pace)
            walk_away, safe_target_r, r_final_reason = self._final_round_projection(ratio_history, floor_ratio)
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
