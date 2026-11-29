"""Smart budget-based product alternatives (interactive UI/API only — excluded from harness text)."""

from __future__ import annotations

from typing import Any

from .policy import PolicyEngine


def find_budget_alternatives(
    store: dict[str, dict[str, Any]],
    policy: dict[str, Any],
    sku: str | None = None,
    budget: int | None = None,
    category: str | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """Recommend in-stock alternatives matching category and affordable within budget."""
    pe = PolicyEngine(store, policy)
    reference = store.get(sku) if sku else None
    target_category = category or (reference["category"] if reference else None)
    target_budget = budget if budget is not None else (reference["price"] if reference else None)

    candidates: list[dict[str, Any]] = []
    for cand_sku, row in store.items():
        if cand_sku == sku or row["stock"] <= 0:
            continue
        if target_category and row["category"] != target_category:
            continue
        floor_p = pe.floor(cand_sku)
        if target_budget is not None and floor_p > target_budget:
            continue

        price = row["price"]
        fits_at_list = target_budget is None or price <= target_budget
        savings_vs_ref = (reference["price"] - price) if reference else 0
        # Rank in-stock items whose list price fits budget highest, then closest to target budget
        score = (10000 if fits_at_list else 0) + (price if target_budget is None else -abs(target_budget - price))
        candidates.append(
            {
                "sku": cand_sku,
                "name": row["name"],
                "category": row["category"],
                "brand": row["brand"],
                "price": price,
                "floor_price": floor_p,
                "stock": row["stock"],
                "fits_at_list_price": fits_at_list,
                "negotiable_into_budget": not fits_at_list and floor_p <= (target_budget or price),
                "savings_vs_reference": savings_vs_ref,
                "reason": (
                    f"Same category ({row['category']}), in stock ({row['stock']}), list ₹{price:,}"
                    if fits_at_list
                    else f"Same category ({row['category']}), list ₹{price:,} negotiable within budget"
                ),
                "_rank": score,
            }
        )

    candidates.sort(key=lambda c: c["_rank"], reverse=True)
    for c in candidates:
        c.pop("_rank", None)

    return {
        "reference": (
            {
                "sku": reference["sku"],
                "name": reference["name"],
                "category": reference["category"],
                "price": reference["price"],
                "stock": reference["stock"],
            }
            if reference
            else None
        ),
        "budget": target_budget,
        "alternatives": candidates[:limit],
    }
