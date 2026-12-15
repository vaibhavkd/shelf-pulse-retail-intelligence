"""Illustrative projection, not a measurement of stock behind a shelf image."""

import math


def project_inventory(counts: dict[str, int], shelf: dict | None) -> dict | None:
    levels = shelf.get("levels", []) if shelf else []
    visible = sum(counts.values())
    if not levels or visible <= 0:
        return None
    try:
        depth = sum(float(level["depth_in"]) for level in levels) / len(levels)
        footprint = sum(float(level["footprint_sq_in"]) for level in levels) / len(levels)
        if not math.isfinite(depth) or not math.isfinite(footprint) or depth <= 0 or footprint <= 0:
            return None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    # Footprint alone cannot reveal depth: approximate each item as a square.
    item_depth = math.sqrt(footprint)
    rows = max(1, math.floor(depth / item_depth))
    per_label = [{"object_class": label, "visible_count": count, "estimated_total": count * rows}
                 for label, count in counts.items() if count > 0]
    return {
        "estimated_total": visible * rows,
        "visible_count": visible,
        "assumed_rows": rows,
        "average_depth_in": round(depth, 3),
        "average_footprint_sq_in": round(footprint, 3),
        "assumed_item_depth_in": round(item_depth, 3),
        "shelf_area_sq_ft": shelf.get("total_area_sq_ft"),
        "per_label": per_label,
        "reasoning": (f"Treat all {visible} visible items as a single front row. Average shelf depth is "
                      f"{depth:.2f} in and average item footprint is {footprint:.2f} sq in. "
                      f"Assuming a square footprint, item depth is √{footprint:.2f} = {item_depth:.2f} in; "
                      f"floor({depth:.2f} ÷ {item_depth:.2f}) gives {rows} rows (minimum 1). "
                      f"{visible} visible × {rows} rows = {visible * rows} estimated items. "
                      "The same visible mix and count are assumed in every row behind the front. "
                      "This is a hypothetical projection, not measured inventory; it may overcount if visible items "
                      "already include rear rows or stock is missing, and may exceed hypothetical shelf capacity."),
    }
