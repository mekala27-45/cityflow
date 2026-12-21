# cityflow

An analytics warehouse and a browser side dashboard over New York City taxi and
for hire vehicle trip records. {{ n:fct_trip_rows }} trips are modelled into a
tested star schema with dbt, every published metric is defined once in a version
controlled metric layer, and a conformed mart layer is queried live in the
browser by DuckDB-WASM over HTTP range requests.

**[Live dashboard](https://mekala27-45.github.io/cityflow/)** ·
[Results](RESULTS.md) · [Architecture](ARCHITECTURE.md) ·
[Data decisions](docs/data.md) · [Metric layer](docs/metrics.md) ·
[Statistics](docs/statistics.md) · [Runbook](docs/runbook.md)

Open **Geography** and pin **JFK Airport** on the pickup map. Turn off the
for-hire service to see how the pickup count changes. You can also choose a
zone with the keyboard. The pin stays in place as you change the filters.

![The hour of week grid and the flow map, both answering live queries](docs/demo.gif)

Every frame above is a query. The grid is
{{ n:rows.agg_hour_of_week_parquet }} published rows read by HTTP range
request, and each filter click runs SQL in the browser against parquet it never
downloads whole.

---

## The finding

A New York taxi tip rate averaged over every payment type is wrong, and the reason
is one column.

Cash trips record a tip of zero. That is a missing value, not a zero: no tip
passed through the meter, so the meter has nothing to record. Averaging tip over
fare across all payment types therefore divides the tips that were observed by a
population that includes {{ n:cash_trips }} trips that could not have been.

Over the yellow and green trips in this warehouse:

| | tip as a share of fare |
| --- | --- |
| Averaged over every payment type | {{ f2:tip_rate_naive_pct }} percent |
| Card payments only, where a tip is observable | {{ f2:tip_rate_correct_pct }} percent |

The naive figure understates the real one by
{{ f1:tip_rate_understatement_pct }} percent of itself. `tip_pct` is modelled
as NULL wherever the payment channel cannot record a tip, never as zero, and
three dbt tests hold that line. For hire vehicle trips are settled in the app,
so their zeroes are real zeroes and they are included. The reasoning is in
[docs/data.md](docs/data.md#the-tip-trap).

---

## Where the numbers come from

**Read this before quoting any figure in this repository.**

Every figure in this repository was measured on the `{{ raw:backend }}` backend:
the trip record parquet the New York City Taxi and Limousine Commission
publishes, {{ n:source_files }} files and {{ f1:source_gb }} GB over
{{ n:months }} months, {{ month:window.start }} to {{ month:window.end }}.
{{ n:source_rows }} source rows were read, {{ n:quarantined_rows }} of them
quarantined by name, and {{ n:fct_trip_rows }} modelled.

The machine this repository was written on cannot reach the TLC distribution
host, so the published build runs on a GitHub Actions runner that can.
[`refresh.yml`](.github/workflows/refresh.yml) reads the footer of every file in
the window before downloading any of them, rebuilds the warehouse, re-derives
every figure in every document and opens a pull request whose description lists
each figure that moved. Reading those footers first is how the build learned two
things no fixture could have told it, both in
[docs/data.md](docs/data.md#provenance): the yellow files spell one column
differently from February 2023, and the airport fee was charged from April 2021,
nine months before the date this pipeline's vintage table first gave it.

The pipeline has two ingest backends behind one interface, and they take the
same path through the vintage mapping, the normalizer, the quarantine rules and
the warehouse.

- `tlc` reads the published TLC parquet over HTTPS. It is what `make
  ingest-tlc` runs, and what every published figure comes from.
- `synthetic` runs a seeded generator that reproduces the TLC schema **and its
  defects**: per vintage column drift, cash trips recording a tip of zero,
  timestamps outside the file's own month, unknown zones 264 and 265, negative
  durations, exact duplicates, and surcharge columns null before the month they
  were introduced. CI builds it end to end on every push, at a scale that
  finishes in a minute, and every quarantine rule is tested against it, because
  a rule needs a fixture that contains its defect at a known rate.

The zone geometry, the zone names and the boroughs are the real TLC shapefile.
Nothing here is typed by hand.

---

## What it does

```
  SOURCE
  TLC trip record parquet, yellow + green + for hire, or the seeded generator
        |  ingest        per vintage schema mapping, quarantine, one month at a time
        v
  warehouse.duckdb       local, gitignored, every trip at trip grain
        |  dbt staging   typing, derivation, the quarantine marts
        |  dbt marts     star schema, fct_trip incremental by month
        v
  +--------------------------------------------------------------+
  |  fct_trip, the grain                                          |
  |  dim_zone  dim_date  dim_hour  dim_service  dim_ratecode      |
  +---------------------------+----------------------------------+
                              |  publish
                              v
  +--------------------------------------------------------------+
  |  SHIPPED LAYER, what the browser can reach                    |
  |  additive components only, never a rate                       |
  +---------------------------+----------------------------------+
                              |  HTTP range requests
                              v
  +--------------------------------------------------------------+
  |  BROWSER: DuckDB-WASM in a worker                             |
  |  every filter is a real SQL query                             |
  +--------------------------------------------------------------+
```

{{ n:fct_trip_rows }} rows at trip grain are summarized into
{{ f1:shipped_mb }} MB that the browser queries, {{ n:shipped_files }} files
with the largest at {{ f1:largest_shipped_mb }} MB, which is
{{ f0:summarization_ratio }} trips for every megabyte shipped. The detail lives in
the warehouse and the browser queries conformed aggregates. That is not a
workaround for a static host, it is how BI works, and
[ARCHITECTURE.md](ARCHITECTURE.md) says why at length because it is the question
this design gets asked.

Six panels, each headed by the question it answers rather than its topic:

1. What does a normal week look like, and when did that change?
2. Where do trips start and end, and how concentrated is that?
3. How do trips differ by hour, and what does that cost the rider?
4. How have yellow, green and for hire vehicles traded share?
5. Can you trust these numbers?
6. Where does each number come from?

---

## The parts worth looking at

**The metric layer.** {{ n:metric_count }} metrics, each defined once in
[`metrics/metrics.yml`](metrics/metrics.yml), each carrying two expressions: one
over `fct_trip` and one over the additive components of the shipped aggregates.
`cityflow reconcile` runs both across four grains and fails the build when they
disagree. A metric layer that cannot prove the shipped copy agrees with the
warehouse is a document about the code rather than a constraint on it. A second
gate scans the dashboard source and fails if it computes a metric the layer
already defines.

**The quarantine.** {{ n:quarantined_rows }} rows,
{{ f4:quarantine_share_pct }} percent of source, caught by
{{ n:quarantine_rules_fired }} named rules. Nothing is deleted. Every rejected
row is logged with the rule that caught it, the counts are on the dashboard, and
the identity `source rows = clean rows + sum(quarantine counts)` is asserted
after every month. A pipeline that cannot say where its rejected rows went does
not get to call itself clean.

**Unknown zones.** Zone ids 264 and 265 mean the TLC could not determine the
location. They carry {{ n:unknown_zone_trips }} trips,
{{ f2:unknown_zone_share_pct }} percent of the total. They are kept, flagged,
and excluded from geographic aggregates only, with the exclusion and its share
stated on the map. Dropping them is the easy version and it biases every total.

**The statistics.** Wilson intervals on every proportion, not the normal
approximation. STL with gap detection. PELT changepoints written out rather than
imported. And {{ n:zone_comparisons }} zone comparisons corrected with
Benjamini-Hochberg: {{ n:zone_comparisons_naive_significant }} of them are
significant at an uncorrected five percent threshold, against
{{ f0:zone_comparisons_expected_by_chance }} that would be by chance alone, and
{{ n:zone_comparisons_after_bh }} survive the correction. The zones genuinely
differ, most of them by points rather than fractions of a point, and behind the
busiest, with millions of observable trips, even a difference of a few
hundredths of a point is significant. So the panel puts the size of each
difference and its interval first and the comparison count on screen. [docs/statistics.md](docs/statistics.md) has the
argument.

**The schema change.** The window spans the month the airport fee is first
charged. The republished parquet carries an `airport_fee` column back to 2019,
all but empty for two years, and `mart_null_rates` shows the modelled column
carrying the fee from {{ month:airport_fee_first_populated }}. That month came
from a census of the column in every published file, after the vintage table
had first put it nine months later. Before it, and in every green month, since
green never collects the fee, the column is NULL:
{{ n:airport_fee_null_months }} service months are entirely null. A column a
vintage does not collect is modelled as NULL and never as zero, so the series
shows a gap rather than a step up from nothing.

**The gates.** Every one of these fails the build.

| gate | what it refuses |
| --- | --- |
| `make claims` | a figure in any document that the warehouse does not produce |
| `make reconcile` | the shipped aggregates disagreeing with the warehouse |
| `make metric-gate` | the dashboard computing a metric the layer defines |
| `make size` | a shipped file past {{ f0:file_budget_mb }} MB |
| `make palette` | a colour scale that fails contrast, separation or colour vision deficiency checks |
| `make lint` | an em dash, a type error, a lint error, unformatted SQL |
| `make test` | a failing test, or coverage below 80 percent |

Each gate has a test that breaks something on purpose. A gate whose only test
asserts that the current tree passes is not a gate, which is a lesson from the
previous build in this series where two wrong figures sat in a document while
four such tests passed.

---

## Running it

```bash
make install        # uv sync, npm ci
make doctor         # what this machine can and cannot do
make pipeline       # zones, ingest, dbt, publish, reconcile, docs
make gates          # every gate
make web            # the static dashboard export
```

Against the real TLC files:

```bash
make ingest-tlc && make transform publish reconcile docs
```

The claim gate re-derives every figure in every document from the rebuilt
warehouse, so a number that moves shows up as a diff rather than as a surprise.
[docs/runbook.md](docs/runbook.md) covers the failure modes that actually
happen.

---

## Stack

DuckDB as the engine, everywhere: the pipeline, the warehouse, and the browser.
dbt-core with dbt-duckdb for the modelling, {{ n:dbt_models }} models and
{{ n:dbt_tests }} data tests. Python 3.12 in a uv workspace, ruff and mypy
strict. scipy and statsmodels underneath a typed statistics package. Next.js
static export with TypeScript strict and Tailwind, Observable Plot for the
grammar of graphics work, MapLibre for the geography, and one hand built D3
layered graph for the lineage panel. DuckDB-WASM in a web worker, reading
parquet by HTTP range request from a static host.

## Layout

```
packages/core      configuration, schemas, the DuckDB session factory
packages/ingest    source registry, per vintage mapping, quarantine, generator
packages/stats     Wilson, STL, PELT, Benjamini-Hochberg, each independently tested
packages/publish   aggregate builders, the metric layer, reconcile, the manifest
transform/         the dbt project: staging, marts, tests, exposures
metrics/           metrics.yml, the single definition of every published number
scripts/           the gates, the palette validator, the query benchmark
web/               the dashboard and its shipped data
docs/templates/    every document, rendered from the manifest and never edited
```

Documents are rendered, not written. `docs/templates/README.md` is the source of
this file; editing `README.md` directly makes `make claims` fail with a diff.

## Licence

Apache 2.0.
