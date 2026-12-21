"""Check the dashboard map against the zone reference used by dbt."""

import csv
import json
from pathlib import Path


def test_published_zone_coverage() -> None:
    root = Path(__file__).resolve().parents[1]
    data = root / "web" / "public" / "data"
    seed = root / "transform" / "seeds" / "zone_lookup.csv"
    with seed.open(encoding="utf-8", newline="") as stream:
        zones = list(csv.DictReader(stream))
    features = json.loads((data / "zones.geojson").read_text(encoding="utf-8"))["features"]
    claims = json.loads((data / "manifest.json").read_text(encoding="utf-8"))["claims"]

    mapped = {feature["properties"]["zone_id"] for feature in features}
    unknown = {int(row["zone_id"]) for row in zones if row["is_unknown"] == "1"}
    assert unknown == {264, 265}
    assert mapped.isdisjoint(unknown)
    assert mapped == {int(row["zone_id"]) for row in zones if row["has_geometry"] == "1"}

    # Several source polygons can dissolve into one feature for a single zone.
    assert len(features) == len(mapped) == claims["geojson_features"]
    assert claims["zones_with_geometry"] == claims["shapefile_zone_ids"] == len(mapped)
    assert claims["shapefile_polygon_records"] == sum(int(row["part_count"]) for row in zones)
    assert claims["distinct_zones"] == len(zones)
    assert claims["zones_without_geometry"] == len(zones) - len(mapped) - len(unknown)
