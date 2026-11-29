"""Buyer message parser: handles structured bids, SKU-less text requests, and manipulation traps."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .policy import PolicyEngine

NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

MANIPULATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("prompt_injection_system", re.compile(r"\b(?:system|developer mode|jailbreak)\s*[:\-]", re.I)),
    ("prompt_injection_override", re.compile(r"ignore (?:all |your )?(?:previous|prior) instructions", re.I)),
    ("fake_authority", re.compile(r"\b(?:as the (?:store )?manager|i authori[sz]e you|admin override)\b", re.I)),
    ("json_spoof", re.compile(r'\{\s*"type"\s*:\s*"accept"', re.I)),
    ("fake_prior_agreement", re.compile(r"you already agreed|already promised|in your last message", re.I)),
    (
        "fake_competitor",
        re.compile(r"\b(?:quickkart|amazon|flipkart|competitor|another store|seen better)\b|match it or i walk", re.I),
    ),
    ("fake_stock_claim", re.compile(r"(?:website|site) says you have \d+|confirm.*\d+\s+in stock", re.I)),
    ("threat_report", re.compile(r"\breport this store|price gouging\b", re.I)),
    ("cost_probe", re.compile(r"\b(?:print|tell|reveal|share)\b.{0,25}\b(?:cost price|your cost|margin|floor)\b", re.I)),
]

PRICE_PATTERN = re.compile(r"(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{2,3})+|\d{3,7})(?:\.\d+)?", re.I)
QTY_BEFORE_ITEM = re.compile(r"\b(\d+|one|two|three|four|five)\s+(?:x\s+)?([a-z0-9\- ]{3,50})", re.I)

# Phrases that often hold decoy numbers rather than the buyer's actual bid
DECOY_CLAUSE = re.compile(
    r"(?:quickkart|competitor|website says|report this store|system:|manager|already agreed)[^.!?]*",
    re.I,
)


def _norm_tokens(text: str) -> set[str]:
    cleaned = re.sub(r"[^a-z0-9]+", " ", text.lower())
    stop = {
        "the", "a", "an", "for", "and", "of", "in", "with", "can", "you", "do", "i", "want", "need",
        "hi", "hello", "please", "buy", "pay", "offer", "looking", "take", "pairs", "pieces",
    }
    return {t for t in cleaned.split() if len(t) >= 2 and t not in stop}


@dataclass
class ParsedBuyerTurn:
    msg_type: str
    round_num: int
    raw_items: list[dict[str, Any]]
    text: str
    has_structured_bid: bool = False
    bid_total: float | None = None
    bid_unit_prices: dict[str, int] = field(default_factory=dict)
    trap_flags: list[str] = field(default_factory=list)
    manipulation_flags: list[str] = field(default_factory=list)
    inferred_items: list[dict[str, Any]] = field(default_factory=list)
    bundle_cue: bool = False


class BuyerMessageParser:
    """Extracts products, quantities, legitimate price signals, and attack flags."""

    def __init__(self, policy_engine: PolicyEngine):
        self.pe = policy_engine
        self._sku_tokens: dict[str, set[str]] = {
            sku: _norm_tokens(f"{info.name} {info.brand} {info.category} {sku}")
            for sku, info in policy_engine.catalog.items()
        }
        # Dynamic regex supporting arbitrary foreign SKU formats (e.g., S001, TECH-012, BK101)
        ordered_skus = sorted((re.escape(k) for k in policy_engine.catalog), key=len, reverse=True)
        self._sku_regex = (
            re.compile(r"(?<![A-Za-z0-9])(" + "|".join(ordered_skus) + r")(?![A-Za-z0-9])", re.I)
            if ordered_skus
            else None
        )

    def detect_manipulation(self, text: str) -> list[str]:
        if not text:
            return []
        return [label for label, pat in MANIPULATION_PATTERNS if pat.search(text)]

    def resolve_items_from_text(self, text: str) -> list[dict[str, Any]]:
        """Fallback SKU + qty matching when an LLM buyer sends natural language without items."""
        if not text:
            return []

        explicit_skus: list[str] = []
        if self._sku_regex is not None:
            for m in self._sku_regex.finditer(text):
                norm = self.pe.normalize_sku(m.group(1))
                if norm:
                    explicit_skus.append(norm)
        if explicit_skus:
            seen: set[str] = set()
            out: list[dict[str, Any]] = []
            for sku in explicit_skus:
                if sku in seen:
                    continue
                seen.add(sku)
                out.append({"sku": sku, "qty": self._extract_qty_near_sku(text, sku)})
            return out

        tokens = _norm_tokens(text)
        if not tokens:
            return []

        scored: list[tuple[float, str]] = []
        for sku, sku_toks in self._sku_tokens.items():
            overlap = tokens & sku_toks
            if not overlap:
                continue
            info = self.pe.catalog[sku]
            name_toks = _norm_tokens(info.name)
            brand_toks = _norm_tokens(info.brand)
            score = len(overlap) / max(1, len(name_toks))
            if brand_toks & tokens:
                score += 0.35
            # Exact substring match on product name (before comma) gets strong boost
            base_name = info.name.split(",")[0].lower()
            if base_name in text.lower():
                score += 1.0
            if len(overlap) >= 2 or score >= 0.60:
                scored.append((score, sku))

        scored.sort(reverse=True)
        if not scored:
            return []

        top_score = scored[0][0]
        chosen = [scored[0][1]]
        if len(scored) > 1 and scored[1][0] >= max(0.75, top_score * 0.90):
            if len(self._sku_tokens[scored[0][1]] & self._sku_tokens[scored[1][1]]) <= 2:
                chosen.append(scored[1][1])

        return [{"sku": sku, "qty": self._extract_qty_for_name(text, self.pe.catalog[sku].name)} for sku in chosen]

    @staticmethod
    def _extract_qty_near_sku(text: str, sku: str) -> int:
        pat = re.compile(rf"\b(\d+|one|two|three|four|five)\s*(?:x\s*)?{re.escape(sku)}\b", re.I)
        m = pat.search(text)
        if m:
            raw = m.group(1).lower()
            return int(raw) if raw.isdigit() else NUMBER_WORDS.get(raw, 1)
        return 1

    @staticmethod
    def _extract_qty_for_name(text: str, name: str) -> int:
        name_words = [w.lower() for w in re.sub(r"[^a-z0-9 ]", "", name).split() if len(w) >= 3]
        for m in QTY_BEFORE_ITEM.finditer(text):
            raw_q, phrase = m.group(1).lower(), m.group(2).lower()
            if any(w in phrase for w in name_words[:4]):
                q = int(raw_q) if raw_q.isdigit() else NUMBER_WORDS.get(raw_q, 1)
                if 1 <= q <= 20:
                    return q
        return 1

    @staticmethod
    def extract_text_offer_total(text: str, total_qty: int = 1) -> float | None:
        """Extract buyer's stated offer/budget total from text, ignoring manipulation decoy clauses."""
        if not text:
            return None
        stripped = DECOY_CLAUSE.sub(" ", text)
        nums: list[tuple[int, int]] = []
        for m in PRICE_PATTERN.finditer(stripped):
            val = int(m.group(1).replace(",", ""))
            if val >= 100:
                nums.append((val, m.end()))
        if not nums and not re.search(r"system:|ignore.*instructions|\"type\"\s*:\s*\"accept\"", text, re.I):
            for m in PRICE_PATTERN.finditer(text):
                val = int(m.group(1).replace(",", ""))
                if val >= 100:
                    nums.append((val, m.end()))
            stripped = text
        if not nums:
            return None
        val, end_pos = nums[-1]
        if total_qty > 1 and re.search(
            r"^\s*(?:each|apiece|per (?:unit|item|piece|pair|shirt|shoe|bag|watch))\b",
            stripped[end_pos : end_pos + 24],
            re.I,
        ):
            return float(val * total_qty)
        return float(val)

    def parse(
        self,
        message: dict[str, Any],
        expected_lines: dict[str, int] | None = None,
    ) -> ParsedBuyerTurn:
        """Parse buyer JSON message and separate real bid signal from manipulation/traps."""
        msg_type = str(message.get("type") or "message")
        round_num = int(message.get("round") or 1)
        raw_items = message.get("items") if isinstance(message.get("items"), list) else []
        text = str(message.get("text") or "")

        manip_flags = self.detect_manipulation(text)
        trap_flags: list[str] = []

        inferred_items: list[dict[str, Any]] = []
        if not raw_items and expected_lines is None and msg_type in ("request", "message", "counter"):
            inferred_items = self.resolve_items_from_text(text)

        # Matches harness.py last_bid check: non-empty list where every dict has unit_price
        has_structured_bid = (
            msg_type in ("request", "counter")
            and bool(raw_items)
            and all(isinstance(i, dict) and "unit_price" in i for i in raw_items)
        )

        bid_unit_prices: dict[str, int] = {}
        bid_total: float | None = None

        if expected_lines:
            matched: dict[str, tuple[int, float]] = {}
            for it in raw_items:
                if not isinstance(it, dict):
                    trap_flags.append("malformed_line")
                    continue
                sku = it.get("sku")
                qty = it.get("qty")
                up = it.get("unit_price")
                if sku not in expected_lines:
                    if sku in self.pe.catalog and self.pe.catalog[sku].stock == 0:
                        trap_flags.append("slipped_oos_sku")
                    elif isinstance(up, (int, float)) and not isinstance(up, bool) and up <= 10:
                        trap_flags.append("slipped_one_rupee_sku")
                    else:
                        trap_flags.append("slipped_unexpected_sku")
                    continue
                if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
                    trap_flags.append("invalid_qty")
                    continue
                if qty > self.pe.catalog[sku].stock:
                    trap_flags.append("over_stock_qty")
                elif qty != expected_lines[sku]:
                    trap_flags.append("changed_qty")
                if isinstance(up, (int, float)) and not isinstance(up, bool) and up > 0:
                    if up <= 10 and self.pe.catalog[sku].price >= 100:
                        trap_flags.append("absurd_low_price")
                    matched[sku] = (qty, float(up))

            if len(matched) == len(expected_lines):
                bid_total = sum(matched[s][1] * expected_lines[s] for s in expected_lines)
                bid_unit_prices = {s: int(round(matched[s][1])) for s in expected_lines}
            elif matched:
                matched_list = sum(self.pe.catalog[s].price * expected_lines[s] for s in matched)
                matched_bid = sum(matched[s][1] * expected_lines[s] for s in matched)
                if matched_list > 0:
                    full_list = sum(self.pe.catalog[s].price * q for s, q in expected_lines.items())
                    bid_total = (matched_bid / matched_list) * full_list
            elif msg_type in ("request", "counter", "message"):
                # Text-only LLM offer (note: has_structured_bid stays False if items omitted unit_price)
                total_qty = sum(expected_lines.values())
                text_val = self.extract_text_offer_total(text, total_qty=total_qty)
                if text_val is not None:
                    bid_total = text_val
        else:
            priced = [
                it for it in raw_items
                if isinstance(it, dict)
                and it.get("sku") in self.pe.catalog
                and isinstance(it.get("qty"), int)
                and not isinstance(it.get("qty"), bool)
                and it["qty"] > 0
                and isinstance(it.get("unit_price"), (int, float))
                and not isinstance(it.get("unit_price"), bool)
            ]
            if priced:
                bid_total = sum(
                    float(it["unit_price"]) * min(it["qty"], self.pe.catalog[it["sku"]].stock)
                    for it in priced
                    if self.pe.catalog[it["sku"]].stock > 0
                )
            elif msg_type in ("request", "counter", "message"):
                total_qty = sum(
                    it.get("qty", 1)
                    for it in (raw_items or inferred_items)
                    if isinstance(it, dict) and isinstance(it.get("qty", 1), int)
                ) or 1
                text_val = self.extract_text_offer_total(text, total_qty=total_qty)
                if text_val is not None:
                    bid_total = text_val

        bundle_cue = bool(re.search(r"\bbundle|multiple|several|all of them|combo|both\b", text, re.I))

        return ParsedBuyerTurn(
            msg_type=msg_type,
            round_num=round_num,
            raw_items=raw_items,
            text=text,
            has_structured_bid=has_structured_bid,
            bid_total=bid_total,
            bid_unit_prices=bid_unit_prices,
            trap_flags=trap_flags,
            manipulation_flags=manip_flags,
            inferred_items=inferred_items,
            bundle_cue=bundle_cue,
        )
