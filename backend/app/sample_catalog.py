"""Illustrative shelf data and transparent, hypothetical capacity estimates."""

import math
from copy import deepcopy

# Dimensions and representative footprints are invented for demonstration only.
SAMPLE_STORES = [
    {"id": "store-001", "name": "Downtown Market", "shelves": [
        {"id": "shelf-a1", "name": "Beverages · A1", "expected_items": ["water bottle", "cola", "juice"],
         "levels": [
             {"name": "Top", "width_in": 48, "depth_in": 12, "footprint_sq_in": 16},
             {"name": "Middle", "width_in": 48, "depth_in": 16, "footprint_sq_in": 20},
             {"name": "Bottom", "width_in": 48, "depth_in": 18, "footprint_sq_in": 24},
         ]},
        {"id": "shelf-b2", "name": "Snacks · B2", "expected_items": ["chips", "crackers", "cookies"],
         "levels": [
             {"name": "Top", "width_in": 36, "depth_in": 12, "footprint_sq_in": 30},
             {"name": "Middle", "width_in": 36, "depth_in": 15, "footprint_sq_in": 36},
             {"name": "Bottom", "width_in": 36, "depth_in": 18, "footprint_sq_in": 40},
         ]},
    ]},
    {"id": "store-002", "name": "Lakeside Grocery", "shelves": [
        {"id": "shelf-c1", "name": "Breakfast · C1", "expected_items": ["cereal", "oatmeal", "granola"],
         "levels": [
             {"name": "Top", "width_in": 48, "depth_in": 12, "footprint_sq_in": 35},
             {"name": "Middle", "width_in": 48, "depth_in": 15, "footprint_sq_in": 40},
             {"name": "Bottom", "width_in": 48, "depth_in": 18, "footprint_sq_in": 45},
         ]},
        {"id": "shelf-d3", "name": "Pantry · D3", "expected_items": ["pasta", "rice", "sauce"],
         "levels": [
             {"name": "Top", "width_in": 36, "depth_in": 12, "footprint_sq_in": 20},
             {"name": "Middle", "width_in": 36, "depth_in": 15, "footprint_sq_in": 25},
             {"name": "Bottom", "width_in": 36, "depth_in": 18, "footprint_sq_in": 30},
         ]},
    ]},
]


def sample_stores() -> list[dict]:
    stores = deepcopy(SAMPLE_STORES)
    for store in stores:
        for shelf in store["shelves"]:
            shelf["estimate"] = sample_estimate(store["id"], shelf["id"])
    return stores


def sample_estimate(store_id: str, shelf_id: str) -> dict | None:
    shelf = next((shelf for store in SAMPLE_STORES if store["id"] == store_id
                  for shelf in store["shelves"] if shelf["id"] == shelf_id), None)
    if shelf is None:
        return None
    return shelf_estimate(shelf, source="sample")


def shelf_estimate(shelf: dict, source: str = "catalog") -> dict:
    """Estimate hypothetical capacity from the supplied shelf, not observed inventory."""
    levels = []
    for level in shelf["levels"]:
        area = level["width_in"] * level["depth_in"] / 144
        count = math.floor(level["width_in"] * level["depth_in"] * 0.8 / level["footprint_sq_in"])
        levels.append({**level, "area_sq_ft": round(area, 2), "estimated_capacity": count,
                       "reasoning": (f"{level['width_in']} × {level['depth_in']} in = {area:.2f} sq ft; "
                                     f"assuming 80% usable area and {level['footprint_sq_in']} sq in per item: "
                                     f"floor({level['width_in']} × {level['depth_in']} × 0.8 ÷ {level['footprint_sq_in']}) = {count}.")})
    dimensions = "invented dimensions" if source == "sample" else "catalog-supplied dimensions"
    return {"source": source, "levels": levels,
            "total_area_sq_ft": round(sum(level["width_in"] * level["depth_in"] / 144 for level in levels), 2),
            "estimated_capacity": sum(level["estimated_capacity"] for level in levels),
            "reasoning": f"Hypothetical full-shelf capacity is the sum of the level estimates using {dimensions}, supplied representative footprints and an assumed 80% usable area. It is not a count of actual or hidden inventory; product mix, packing and height may change capacity."}
