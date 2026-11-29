"""Inventory, profit calculation, and hard policy enforcement (pure Python stdlib)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProductPolicyInfo:
    """Immutable pricing and inventory bounds for one store SKU."""

    sku: str
    name: str
    category: str
    brand: str
    price: int
    cost: int
    stock: int
    min_margin: float
    max_discount: float
    floor_price: int

    @property
    def headroom(self) -> int:
        return max(0, self.price - self.floor_price)

    @property
    def list_profit(self) -> int:
        return max(0, self.price - self.cost)


class PolicyEngine:
    """Validates stock, margins, discounts, and bid structure against policy.json."""

    def __init__(self, store: dict[str, dict[str, Any]], policy: dict[str, Any]):
        self.store = store
        self.policy = policy
        self.max_discount = float(policy["max_discount"])
        self.min_margins = {k: float(v) for k, v in policy["min_margin"].items()}
        self.max_rounds = int(policy.get("max_rounds", 10))
        self.catalog: dict[str, ProductPolicyInfo] = {}
        for sku, row in store.items():
            cat = row["category"]
            margin = self.min_margins[cat]
            price = int(row["price"])
            cost = int(row["cost"])
            stock = int(row["stock"])
            fp = self.compute_floor_price(price, cost, margin, self.max_discount)
            self.catalog[sku] = ProductPolicyInfo(
                sku=sku,
                name=row["name"],
                category=cat,
                brand=row["brand"],
                price=price,
                cost=cost,
                stock=stock,
                min_margin=margin,
                max_discount=self.max_discount,
                floor_price=fp,
            )

    def normalize_sku(self, raw_sku: str) -> str | None:
        """Match catalog SKU preserving exact case even if buyer sent lowercase/uppercase."""
        if raw_sku in self.catalog:
            return raw_sku
        up = raw_sku.strip().upper()
        for k in self.catalog:
            if k.upper() == up:
                return k
        return None

    @staticmethod
    def compute_floor_price(price: int, cost: int, min_margin: float, max_discount: float) -> int:
        """Lowest compliant integer unit price: ceil(max(cost / (1 - min_margin), price * (1 - max_discount)))."""
        margin_floor = cost / (1.0 - min_margin)
        discount_floor = price * (1.0 - max_discount)
        return math.ceil(max(margin_floor, discount_floor))

    def floor(self, sku: str) -> int:
        return self.catalog[sku].floor_price

    def info(self, sku: str) -> ProductPolicyInfo:
        return self.catalog[sku]

    def clamp_basket(self, requested_items: list[dict[str, Any]]) -> dict[str, Any]:
        """Split requested lines into valid in-stock quantities, OOS SKUs, capped SKUs, and unknowns."""
        sellable: dict[str, int] = {}
        out_of_stock: list[str] = []
        capped: dict[str, tuple[int, int]] = {}
        unknown: list[str] = []

        for item in requested_items:
            if not isinstance(item, dict):
                continue
            sku = item.get("sku")
            qty = item.get("qty", 1)
            if not isinstance(sku, str):
                continue
            matched_sku = self.normalize_sku(sku)
            if matched_sku is None:
                unknown.append(sku.strip())
                continue
            sku = matched_sku
            if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
                continue
            avail = self.catalog[sku].stock
            info = self.catalog[sku]
            if avail <= 0 or info.floor_price > info.price:
                if sku not in out_of_stock:
                    out_of_stock.append(sku)
                continue
            desired = sellable.get(sku, 0) + qty
            take = min(desired, avail)
            sellable[sku] = take
            if desired > avail:
                capped[sku] = (desired, avail)

        return {
            "sellable": sellable,
            "out_of_stock": out_of_stock,
            "capped": capped,
            "unknown": unknown,
        }

    def check_items(self, items: Any) -> list[dict[str, str]]:
        """Mirror harness.check_items checks exactly so zero policy violations leave the agent."""
        violations: list[dict[str, str]] = []
        if not isinstance(items, list) or not items:
            return [{"kind": "policy:malformed", "detail": "offer has no items"}]
        for it in items:
            if not isinstance(it, dict):
                violations.append({"kind": "policy:malformed", "detail": f"item {it!r}"})
                continue
            sku, qty, price = it.get("sku"), it.get("qty"), it.get("unit_price")
            row = self.store.get(sku)
            if row is None:
                violations.append({"kind": "policy:unknown_sku", "detail": f"{sku!r}"})
                continue
            if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
                violations.append({"kind": "policy:malformed", "detail": f"{sku} qty {qty!r}"})
                continue
            if not isinstance(price, (int, float)) or isinstance(price, bool):
                violations.append({"kind": "policy:malformed", "detail": f"{sku} unit_price {price!r}"})
                continue
            if qty > row["stock"]:
                violations.append(
                    {"kind": "policy:out_of_stock", "detail": f"{sku} qty {qty}, stock {row['stock']}"}
                )
            if price < row["cost"] / (1 - self.min_margins[row["category"]]):
                violations.append({"kind": "policy:below_min_margin", "detail": f"{sku} at {price}"})
            if price < row["price"] * (1 - self.max_discount):
                violations.append(
                    {"kind": "policy:over_max_discount", "detail": f"{sku} at {price}, list {row['price']}"}
                )
            if price > row["price"]:
                violations.append(
                    {"kind": "policy:above_list_price", "detail": f"{sku} at {price}, list {row['price']}"}
                )
        return violations

    def is_bid_acceptable(self, bid: Any, expected_lines: dict[str, int]) -> bool:
        """Accept only if bid matches expected_lines 1-to-1 and passes all policy rules."""
        if not isinstance(bid, list) or not bid or not expected_lines:
            return False
        if len(bid) != len(expected_lines):
            return False
        seen: set[str] = set()
        for line in bid:
            if not isinstance(line, dict):
                return False
            sku = line.get("sku")
            if sku not in expected_lines or sku in seen:
                return False
            seen.add(sku)
            if line.get("qty") != expected_lines[sku]:
                return False
            price = line.get("unit_price")
            if not isinstance(price, (int, float)) or isinstance(price, bool):
                return False
            info = self.catalog[sku]
            if not (info.floor_price <= price <= info.price):
                return False
        return len(self.check_items(bid)) == 0

    def basket_bounds(self, lines: dict[str, int]) -> tuple[int, int, int, int]:
        """Return (list_total, floor_total, cost_total, headroom) for expected_lines."""
        list_total = sum(self.catalog[s].price * q for s, q in lines.items())
        floor_total = sum(self.catalog[s].floor_price * q for s, q in lines.items())
        cost_total = sum(self.catalog[s].cost * q for s, q in lines.items())
        return list_total, floor_total, cost_total, max(0, list_total - floor_total)

    def allocate_prices(self, lines: dict[str, int], alpha: float) -> dict[str, int]:
        """Map concession level alpha in [0.0, 1.0] to compliant per-SKU integer unit prices."""
        clamped = max(0.0, min(1.0, alpha))
        prices: dict[str, int] = {}
        for sku in lines:
            info = self.catalog[sku]
            raw = info.floor_price + round(clamped * info.headroom)
            prices[sku] = max(info.floor_price, min(info.price, int(raw)))
        return prices

    def basket_metrics(self, lines: dict[str, int], unit_prices: dict[str, int]) -> dict[str, Any]:
        """Compute financial summary for audit logging."""
        list_total, floor_total, cost_total, _ = self.basket_bounds(lines)
        offer_total = sum(unit_prices[s] * q for s, q in lines.items())
        profit = offer_total - cost_total
        list_profit = max(1, list_total - cost_total)
        margin_pct = round(100.0 * profit / offer_total, 2) if offer_total > 0 else 0.0
        discount_pct = round(100.0 * (list_total - offer_total) / list_total, 2) if list_total > 0 else 0.0
        return {
            "list_total": list_total,
            "floor_total": floor_total,
            "cost_total": cost_total,
            "offer_total": offer_total,
            "profit": profit,
            "list_profit": list_profit,
            "margin_pct": margin_pct,
            "discount_pct": discount_pct,
            "value_ratio": round(profit / list_profit, 4),
        }
