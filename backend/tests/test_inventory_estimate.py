from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.inventory_estimate import project_inventory
from app.sample_catalog import sample_estimate


def test_projection_uses_average_depth_and_assumed_square_footprint():
    shelf = sample_estimate("store-001", "shelf-a1")
    result = project_inventory({"cola": 30, "water": 16}, shelf)
    assert result["visible_count"] == 46
    assert result["average_depth_in"] == 15.333
    assert result["average_footprint_sq_in"] == 20
    assert result["assumed_rows"] == 3
    assert result["estimated_total"] == 138
    assert [item["estimated_total"] for item in result["per_label"]] == [90, 48]
    assert result["shelf_area_sq_ft"] == 15.33
    assert "single front row" in result["reasoning"] and "not measured inventory" in result["reasoning"]


def test_missing_or_unusable_data_does_not_invent_inventory():
    assert project_inventory({}, sample_estimate("store-001", "shelf-a1")) is None
    assert project_inventory({"cola": 2}, None) is None
    assert project_inventory({"cola": 2}, {"levels": [{"depth_in": 10}]}) is None
    assert project_inventory({"cola": 2}, {"levels": [{"depth_in": 10, "footprint_sq_in": 0}]}) is None
    result = project_inventory({"cola": 2}, {"levels": [{"depth_in": 1, "footprint_sq_in": 100}]})
    assert result["assumed_rows"] == 1 and result["estimated_total"] == 2
