"""The published p95 summary must agree with the individual query measurements."""

import json
import statistics
from pathlib import Path


def test_published_query_latencies() -> None:
    data = Path(__file__).resolve().parents[1] / "web" / "public" / "data"
    bench = json.loads((data / "bench.json").read_text(encoding="utf-8"))
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    p95s = [row["p95_ms"] for row in bench]
    claims = manifest["claims"]

    assert [row["p95_ms"] for row in manifest["bench"]] == p95s
    assert claims["bench_queries"] == len(p95s)
    assert claims["bench_p95_max_ms"] == round(max(p95s), 2)
    assert claims["bench_p95_median_ms"] == round(statistics.median(p95s), 2)
